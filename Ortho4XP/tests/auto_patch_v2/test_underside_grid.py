"""The map of undersides where a pack's author shaped no ground (owner RULINGS
2026-12-21c): made-up models in made-up dumps."""
from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import numpy as np
import pytest
import shapely
from auto_patch_v2.airport import underside_grid as UG
from auto_patch_v2.airport.authored_ground import FREE_PAD, buildings
from auto_patch_v2.airport.underside_grid import (
    among,
    on_columns,
    on_roads,
    one_level,
    under_tracks,
    undersides_of,
    ways_off,
    with_pads,
)
from auto_patch_v2.classify.pad_cut_corridor import trim_cut_corridors
from auto_patch_v2.geom.authored_ground import Bend, Ground, Placed, Shape, on_triangles


def model(path, *slabs, lod=None):
    """An OBJ8 of level slabs ``(x0, z0, x1, z1, y)`` with walls from each down
    to ``y`` 0 (or to a sixth value that is a height) where one asks for them."""
    v, idx = [], []

    def quad(a, b, c, d):
        k = len(v)
        v.extend((a, b, c, d))
        idx.extend((k, k + 1, k + 2, k, k + 2, k + 3))
    for x0, z0, x1, z1, y, *walls in slabs:
        quad((x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1))       # seen from above
        if walls:
            foot = 0.0 if walls[0] == "walls" else walls[0]
            for (a, b), (c, d) in (((x0, z0), (x1, z0)), ((x1, z0), (x1, z1)),
                                   ((x1, z1), (x0, z1)), ((x0, z1), (x0, z0))):
                quad((a, y, b), (c, y, d), (c, foot, d), (a, foot, b))
    lines = ["I", "800", "OBJ", "", f"POINT_COUNTS {len(v)} 0 0 {len(idx)}"]
    lines += [f"VT {x} {y} {z} 0 1 0 0 0" for x, y, z in v]
    lines += [f"IDX {i}" for i in idx]
    if lod:
        lines.append(f"ATTR_LOD {lod} 9000")
    lines.append(f"TRIS 0 {len(idx)}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def areas(tmp_path, rows, ground=None, paved=(), **models):
    for name, slabs in models.items():
        if slabs:
            model(tmp_path / f"{name}.obj", *slabs)
    names = list(models)
    dump = "\n".join([f"OBJECT_DEF {n}.obj" for n in names] + [
        f"OBJECT {names.index(n)} {e} {no} 0" if over is None else
        f"OBJECT_AGL {names.index(n)} {e} {no} {over} 0" for n, e, no, over in rows])
    ground = ground or Ground("", "", "", (), {}, outlines=())
    return ground, undersides_of(str(tmp_path), {"a": dump}, ground,
                                 lambda lon, lat: (lon, lat), 5.0, 3.0, paved=paved)


HALL = [(0, 0, 40, 20, 8.0, "walls")]
ROAD = [(0, 0, 60, 10, 0.0)]


class Dem:
    def z_many(self, x, y):
        return 100.0 + 0.0 * np.asarray(x)


def test_a_hall_stands_on_a_pad_and_a_deck_joins_nothing(tmp_path):
    """The hall's walls stand on one patch, filled; the lean-to on the same
    patch is with it; the deck passing beside at 6 m is an area of its own with
    no pad, at the survey under its origin, and holds the ground down only
    where that comes near it."""
    g, got = areas(tmp_path, [("hall", 0, 0, None), ("shed", 41, 0, None), ("deck", 60, 0, 6.0)],
                   hall=HALL, shed=[(0, 0, 12, 20, 3.0, "walls")], deck=ROAD)
    assert sorted(len(a.origins) for a in got) == [1, 2]
    hall, deck = sorted(got, key=lambda a: -len(a.origins))
    assert hall.stands.area == pytest.approx(53.0 * 20.0, rel=0.15) and deck.stands.is_empty
    assert {round(h): p.area for h, p in deck.over} == {
        6: pytest.approx(600.0, rel=0.15)}
    flat = with_pads(g, got, Dem(), 3.0, 20.0)
    assert [b.source for b in buildings(flat, [])] == [FREE_PAD]        # the hall's, ours
    assert flat.ground() == () and flat.moving() == ()                  # nothing pins the deck
    assert flat.limits() == ()                              # nothing of ours is near it

    class Hill:
        def z_many(self, x, y):
            return np.where((np.asarray(x) > 65.0) & (np.asarray(y) < 20.0), 107.0, 100.0)
    low = min(s.z2[0] for s in with_pads(g, got, Hill(), 3.0, 20.0).limits())
    assert low == pytest.approx(106.0)


def test_a_roof_that_reaches_past_floors_and_walls_changes_no_floor():
    """KLAX, CYYZ, YBBN: a sloping roof 12 m out past all its floors and walls left the grid
    they lay (``IndexError``), and the airport got no ground."""
    from auto_patch_v2.airport.underside_grid import floors_of

    def read(*more):
        t = np.array(_slab(0, 0, 40, 30, 0, 0) + sum(more, []), float)
        return [(q.area, h) for q, h in floors_of(t, lambda q: np.zeros(len(q)), 3.0, 0.05, 2.0)[0]]
    roof = _slab(-12, -12, 52, 15, 4, 17.5), _slab(-12, 15, 52, 42, 17.5, 4)
    assert read(*roof) == read() == [(pytest.approx(1200.0, rel=0.1), 0.0)]


def test_a_sunken_road_is_kept_clear_and_a_cellar_under_a_floor_is_not_dug(tmp_path):
    g, got = areas(tmp_path, [("cut", 0, 0, None), ("house", 0, 60, None)],
                   cut=[(0, 0, 60, 10, -3.0)], house=[(0, 0, 30, 20, 0.0), (0, 0, 30, 20, -3.0)])
    low = {round(h) for a in got for h, p in a.over if p.area > 20.0}
    assert low == {-3}
    assert sum(p.area for a in got for h, p in a.over if h < -1) == pytest.approx(600.0, rel=0.2)


@pytest.mark.parametrize("step, kept", [(0.8, False), (0.2, True)])
def test_no_pad_of_ours_covers_a_road_its_models_draw_a_storey_down(tmp_path, step, kept):
    """KMSP 44.876176,-93.241285: the walls of a road into a tunnel stand at the level all
    round it, and the pad on their plan filled it 7 m up; KSLC 40.792044,-111.993602 the
    same. Nor does a building's footprint over the same models. A dip of less than a storey
    stays the pad's."""
    road = [(10, 4 * k, 20, 4 * k + 4, -step * (k + 1)) for k in range(10)]
    g, got = areas(tmp_path, [("apron", 0, 0, None)], apron=[
        (0, 0, 10, 44, 0.0), (20, 0, 30, 44, 0.0), (10, 40, 20, 44, 0.0),
        (10, -4, 20, 0, 0.0), *road])
    flat = with_pads(
        g, got, SimpleNamespace(z_many=lambda x, y: 100.0 - step * 9.0 * (
            (np.asarray(x) > 10) & (np.asarray(x) < 20))), 3.0, 20.0)
    pads = shapely.union_all([s.polygon for s in flat.shapes if s.kind == "pad"])
    way = shapely.box(11, -39, 19, -1)
    assert pads.intersection(way).area == pytest.approx(way.area if kept else 0.0, abs=1.0)
    assert pads.area > (1200.0 if kept else 880.0)
    law = SimpleNamespace(tables=SimpleNamespace(structures=SimpleNamespace(
        tunnel=SimpleNamespace(admitted_values=(), lane_width_m=3.5, default_lanes=2),
        building_pad=SimpleNamespace(low_level_min_step_m=3.0))))
    built = shapely.union_all(trim_cut_corridors(
        [shapely.box(0, -44, 30, 4)], SimpleNamespace(authored_ground=flat), law))
    assert built.intersection(way).area == pytest.approx(way.area if kept else 0.0, abs=1.0)


@pytest.mark.parametrize("what, over, survey, kept", [
    ("sheet", None, 100.0, False),      # a sheet 4 m under a light on level ground
    ("sheet", None, 96.5, True),        # ... the road of an underpass: the survey is there
    ("pier", 0.0, 100.0, False),        # a bridge's pier drawn 23 m into the ground
    ("sheet", -4.0, 104.0, True),       # the pack itself stands it that low
    ("ramp", None, 100.0, True),        # a road going down under a hall
    ("deck", -1.5, 100.0, True)])       # a bridge over a cut the survey does not show
def test_what_is_drawn_deep_under_level_ground_is_no_road_of_ours(
        tmp_path, what, over, survey, kept):
    """CYYC 51.148307,-113.991924: a sheet 80 m wide 4 m under a guard light, our ground cut
    to it beside the runway; RJTT 35.617619,139.834077: the piers of a bridge.  LSGG
    46.235391,6.113765: a road that goes down to 5 m under the survey stays, to its end."""
    def survey_at(x, y):
        return np.where(np.hypot(x, y) < 2.0, 100.0, survey)
    g, got = areas(tmp_path, [(what, 0, 0, over)], **{what: {
        "sheet": [(3, 3, 63, 43, -4.0 if over is None else 0.0)],
        "pier": [(3, 3, 40, 13, 6.0), (10, 5, 20, 9, -23.0)],
        "ramp": [(3 + 5 * k, 3, 8 + 5 * k, 13, -0.4 * k) for k in range(13)],
        "deck": [(3, 3, 40, 13, 0.0)]}[what]})
    low = [s for s in with_pads(g, got, SimpleNamespace(z_many=survey_at), 3.0, 20.0).limits()
           if min(s.z2) < 99.0]
    assert bool(low) is kept
    assert what != "ramp" or min(min(s.z2) for s in low) == pytest.approx(95.2, abs=0.3)


@pytest.mark.parametrize("shaped, paved", [(False, False), (True, False), (False, True)])
def test_a_road_that_passes_over_another_of_its_own_model_is_a_deck(tmp_path, shaped, paved):
    """LFPO 48.729641,2.369857: a raised road level with the terminal's floor, and 7 m under
    it a road of the same model: our pad filled the raised one, and the road below was cut
    through it.  The cellar of the house beside, under its floor alone, is not dug; where
    the author shaped the ground under the crossing, his heights say what it is; and under
    an apron it is the lid of a tunnel (ESSA 59.642565,17.921679)."""
    his = Ground("", "", "", (Shape("pad", 0, 0, tuple(shapely.box(30, 55, 40, 65).exterior.coords)
                                    [:-1], (93.0,) * 4),), {}, outlines=()) if shaped else None
    apron = [SimpleNamespace(outer=((25, 0), (45, 0), (45, 25), (25, 25)), holes=())] * paved
    _g, got = areas(tmp_path, [("roads", 0, 0, None)], his, apron, roads=[
        (0, -20, 100, -8, 0.0), (0, 0, 20, 20, 0.0), (0, 0, 20, 20, -4.0),       # raised; a house
        (30, -70, 40, 40, -7.0)])                                      # the road below, across it
    stands = shapely.union_all([a.stands for a in got])
    over = shapely.union_all([q for a in got for h, q in a.over if h == pytest.approx(-7.0)])
    crossing, cellar = shapely.box(31, 9, 39, 19), shapely.box(2, -18, 18, -2)
    assert stands.contains(cellar)
    ground = shaped or paved
    assert stands.contains(shapely.box(2, 10, 27, 18)) and stands.contains(crossing) is ground
    assert over.contains(crossing) is not ground


@pytest.mark.parametrize("gap, joined", [(400.0, False), (10.0, True)])
def test_the_ground_at_one_bridge_says_nothing_of_another_s_footings(tmp_path, gap, joined):
    """ESSA 59.642417,17.937221: one model of every bridge along 1.7 km of motorway.  At one
    the road under it is 7 m down and the survey is there; at the other a pier's foot is
    drawn as deep under level ground, and took the model's own origin down with it.  A floor
    drawn in two pieces goes on over the gap between them."""
    road = 20.0 + gap
    g, got = areas(tmp_path, [("bridges", 0, 0, None)], bridges=[
        (3, 3, 40, 13, 6.0), (10, 5, 20, 9, -7.0),
        (road - 30.0, 3, road + 60.0, 13, 6.0), (road, 3, road + 30.0, 43, -7.0)])

    def survey(x, y):
        return np.where(np.asarray(x) > road - 5.0, 93.0, 100.0)
    low = [shapely.Polygon(s.pts) for s in with_pads(
        g, got, SimpleNamespace(z_many=survey), 3.0, 20.0).limits() if min(s.z2) < 95.0]
    assert any(p.bounds[0] > road - 2.0 for p in low)               # the road under the one
    assert any(p.bounds[2] < 25.0 for p in low) is joined           # the pier's foot


def test_only_large_models_off_the_author_s_ground_are_read(tmp_path):
    """A model whose origin is on his ground, one narrower than 8 m, a stand-in
    for afar and a row at a fixed height are none of this map."""
    his = Ground("", "", "", (Shape("pad", 0, 0, ((-5, -5), (5, -5), (5, 5), (-5, 5)),
                                    (90.0,) * 4),), {}, outlines=())
    model(tmp_path / "far.obj", *HALL, lod=500)
    names = {"hall": HALL, "hut": [(0, 0, 5, 5, 3.0, "walls")]}
    assert areas(tmp_path, [("hall", 0, 0, None), ("hut", 90, 0, None)], his, **names)[1] == ()
    dump = "OBJECT_DEF far.obj\nOBJECT_DEF hall.obj\nOBJECT 0 200 0 0\nOBJECT_MSL 1 300 0 95 0"
    assert undersides_of(str(tmp_path), {"a": dump}, his, lambda a, b: (a, b), 5.0, 3.0) == ()


def test_an_area_beside_the_author_s_ground_stands_at_it_and_moves_with_him(tmp_path):
    """Beside an object he stood there; the open edge of his ground, which he blends
    out to the land, says no level (KPHX 33.425222,-112.012716: 1.6 m down)."""
    his = Ground("", "", "", (Shape("pad", 7, 0, ((41, -30), (90, -30), (90, 10), (41, 10)),
                                    (90.0,) * 4),), {}, outlines=(shapely.box(80, -30, 90, 10),))
    assert areas(tmp_path, [("hall", 0, 0, None)], his, hall=HALL)[1][0].level is None
    his = dataclasses.replace(his, outlines=(shapely.box(45, -30, 90, 10),))
    g, got = areas(tmp_path, [("hall", 0, 0, None)], his, hall=HALL)
    g = with_pads(g, got, Dem(), 3.0, 20.0)
    (pad,) = [s for s in g.ground() if s.n in g.added]
    assert (pad.structure, pad.z[0]) == (7, 90.0)
    assert shapely.Polygon(pad.pts).contains(shapely.Point(0.0, 0.0))        # its origin


@pytest.mark.parametrize("other,want", [((), 89.2), (((0, 20, 40, 40, 8.0, "walls"),), 90.0)])
def test_a_pad_under_one_model_reaches_down_to_its_walls_foot(tmp_path, other, want):
    """KMRY's terminal: its walls stand 0.8 m under its level, so the apron beside it
    may lie anywhere between; under two models of a like size nothing says so."""
    apron = Ground("", "", "", (Shape("pad", 7, 0, ((41, -30), (90, -30), (90, 10), (41, 10)),
                                      (90.0,) * 4),), {}, outlines=(shapely.box(41, -30, 90, 10),))
    rows = [("hall", 0, 0, None), *([("next", 0, 30, None)] if other else [])]
    g, got = areas(tmp_path, rows, apron, hall=[(0, 0, 40, 20, 0.0, -0.8), (0, 0, 40, 20, 8.0)],
                   next=[(0, 0, 90, 60, 0.0)] if other else [])
    pad = max((s for s in with_pads(g, got, Dem(), 3.0, 20.0).ground() if s.structure == 7 and s.n),
              key=lambda s: s.polygon.area)
    assert set(pad.z) == {90.0} and min(pad.z2 or pad.z) == pytest.approx(want)


def his(*pads):
    """The author's ground: pads ``(corners, heights)`` of structure 7."""
    return Ground("", "", "", tuple(Shape("pad", 7, k, pts, z) for k, (pts, z) in enumerate(pads)),
                  {}, outlines=tuple(shapely.Polygon(pts) for pts, _z in pads))


def _box(x0, y0, x1, y1, z0, z1=None):
    """A pad over ``x0..x1, y0..y1`` from ``z0`` at its west to ``z1`` at its east."""
    z1 = z0 if z1 is None else z1
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1)), (z0, z1, z1, z0)


APRON = _box(41, -30, 90, 10, 103.0)


def stated(g):
    return [p for p in g.pads if p["level"] is not None]


def test_a_roof_over_his_apron_says_nothing_of_the_level(tmp_path):
    """(1) The hall's roof overhangs his apron 8 m up; its walls stand 1 m
    from it: the level is the apron's, not the apron less the roof."""
    g, got = areas(tmp_path, [("hall", 0, 0, None)], his(APRON),
                   hall=[*HALL, (40, 0, 50, 20, 8.0)])
    (a,) = got
    assert (a.level, a.structure) == (103.0, 7)
    assert [p["level"] for p in stated(with_pads(g, got, Dem(), 3.0, 20.0))] == [103.0]


def test_a_roof_in_a_row_of_its_own_gets_no_pad(tmp_path):
    """(2) One building in two rows at one origin, the roof alone in one: one
    pad at one level, the roof only a limit, no structure of its own."""
    g, got = areas(tmp_path, [("hall", 0, 0, None), ("roof", 0, 0, None)], his(APRON),
                   hall=HALL, roof=[(0, 0, 40, 20, 8.0)])
    flat = with_pads(g, got, Dem(), 3.0, 20.0)
    assert [p["level"] for p in flat.pads] == [103.0] and flat.moving() == (7,)
    assert len([s for s in flat.shapes if s.kind == "pad"]) == 2     # his and the hall's


def test_a_split_level_hall_stands_on_his_flat_ground(tmp_path):
    """(3) His ground is flat at 100 along a quarter of the contact and a ramp
    100.5..106 along the rest: one flat pad at 100, none of ours to take back."""
    ring = his(_box(-10, -40, 0, 10, 100.0), _box(0, 0, 40, 10, 100.5, 102.5),
               (((30, -30), (40, -30), (40, 0), (30, 0)), (104.5, 104.5, 102.5, 102.5)),
               _box(0, -40, 40, -30, 106.0, 104.5))
    g, got = areas(tmp_path, [("hall", 0, 0, None)], ring, hall=[(0, 0, 30, 30, 8.0, "walls")])
    (a,) = got
    assert a.level == 100.0 and a.contact[0] < 1.0 / 3.0
    flat = with_pads(g, got, Dem(), 3.0, 20.0)
    (pad,) = [s for s in flat.shapes if s.n in flat.added]
    assert set(pad.z) == {100.0} and buildings(flat, []) == []


def test_a_deck_on_nothing_over_his_road_gets_no_pad(tmp_path):
    """(4) A deck 6 m over his road, its origin off his ground: no pad, no
    structure; its underside is a limit at the survey under its origin."""
    road = his(_box(20, -30, 40, 10, 99.0))
    g, got = areas(tmp_path, [("deck", 0, 0, 6.0)], road, deck=ROAD)
    (a,) = got
    assert a.level is None and a.stands.is_empty

    class Hill:
        def z_many(self, x, y):
            return np.where(np.asarray(x) > 30.0, 105.5, 100.0)
    flat = with_pads(g, got, Hill(), 3.0, 20.0)
    assert flat.pads == () and flat.added == frozenset() and flat.moving() == (7,)
    assert {(s.structure, s.z2[0]) for s in flat.limits()} == {(-1, 106.0)}


def test_two_halls_under_one_track_have_two_levels(tmp_path):
    """(5) A track passes over two halls 200 m apart beside his ground at 90
    and 95 m: two pads at their own levels, the track joins neither."""
    ground = his(_box(41, -30, 90, 10, 90.0), _box(241, -30, 290, 10, 95.0))
    rows = [("hall", 0, 0, None), ("hall", 200, 0, None), ("track", -10, 5, 10.0)]
    g, got = areas(tmp_path, rows, ground, hall=HALL, track=[(0, 0, 260, 4, 0.0)])
    flat = with_pads(g, got, Dem(), 3.0, 20.0)
    assert sorted(p["level"] for p in flat.pads) == [90.0, 95.0]
    assert all(p["clash"] == 0.0 and not p["own_shift"] for p in flat.pads)


def _run(path, *corners, wide=4.0, deep=3.0):
    """A deck ``wide`` over side walls ``deep`` through ``corners`` (x, y up)."""
    v, idx = [], []
    for (x0, y0), (x1, y1) in zip(corners, corners[1:]):
        for quad in (((x0, y0, 0.0), (x1, y1, 0.0), (x1, y1, wide), (x0, y0, wide)),
                     *(((x0, y0, z), (x1, y1, z), (x1, y1 - deep, z), (x0, y0 - deep, z))
                       for z in (0.0, wide))):
            idx += [len(v) + k for k in (0, 1, 2, 0, 2, 3)]
            v += quad
    path.write_text("\n".join(
        ["I", "800", "OBJ", "", f"POINT_COUNTS {len(v)} 0 0 {len(idx)}"]
        + [f"VT {x} {y} {z} 0 1 0 0 0" for x, y, z in v] + [f"IDX {i}" for i in idx]
        + [f"TRIS 0 {len(idx)}"]) + "\n", encoding="utf-8", newline="\n")


@pytest.mark.parametrize("corners, stands", [
    (((0, 8.0), (60, 0.2), (150, -7.0)), False),     # (on its way down through its own zero)
    (((0, 8.0), (60, 0.0), (150, 0.0)), True),     # (down to its own zero, and on along it)
])
def test_a_track_that_only_comes_down_through_its_level_has_no_pad(tmp_path, corners, stands):
    """KPHX: the Sky Train on its walls at Terminal 3 comes down past the
    model's zero: a flat pad of 430 m2 there, up to its underside."""
    _run(tmp_path / "track.obj", *corners)
    _g, got = areas(tmp_path, [("track", 0, 0, None)], track=())
    laid = sum(a.stands.area for a in got)
    assert laid > 300.0 if stands else laid < 60.0


def test_a_level_is_the_one_most_of_it_stands_at_not_its_largest_model_s(tmp_path):
    """KPHX: Terminal 3, drawn as twenty models at one height, was put at the
    height of the one track model on its patch, 0.19 m higher."""
    rows = [("part", 0, 0, None), ("part", 14, 0, None), ("part", 28, 0, None),
            ("track", 0, 6, None)]
    held = _held((90.0, 1), (90.0, 1), (90.0, 1), (90.2, 1), how="his ground")
    _g, got = areas(tmp_path, rows, held, part=[(0, 0, 14, 12, 0.0)], track=[(0, 0, 42, 6, 0.0)])
    assert [a.level for a in got] == [90.0]


def test_an_origin_off_its_plan_has_a_disc_never_in_another_pad(tmp_path):
    """(6) A hall drawn 10 m east of its origin: a disc of its pad at its
    level round the origin.  A hall whose origin lies in another's plan: no
    disc there, listed."""
    g, got = areas(tmp_path, [("east", 0, 0, None)], his(_box(51, -30, 90, 10, 90.0)),
                   east=[(10, 0, 50, 20, 8.0, "walls")])
    flat = with_pads(g, got, Dem(), 3.0, 20.0)
    pads = [s for s in flat.shapes if s.n in flat.added]
    assert {z for s in pads for z in s.z} == {90.0}
    assert any(shapely.Polygon(s.pts).contains(shapely.Point(0.0, 0.0)) for s in pads)
    g, got = areas(tmp_path, [("hall", 0, 0, None), ("far", 20, -10, None)],
                   hall=HALL, far=[(60, 0, 100, 20, 8.0, "walls")])
    flat = with_pads(g, got, Dem(), 3.0, 20.0)
    # (the first hall's origin is its plan's corner: a disc there too)
    assert sorted((p["outside"], p["in_other"]) for p in flat.pads) == [(0, 1), (1, 0)]
    hall = min(flat.of("pad"), key=lambda s: shapely.Polygon(s.pts).centroid.x)
    assert not shapely.Polygon(hall.pts).buffer(-0.01).contains(shapely.Point(80.0, -10.0))


def test_a_model_with_a_height_of_its_own_asks_no_disc_at_its_origin(tmp_path):
    """KPHX: 37 discs 3 m wide at the origins of models the pack we write puts
    at their height, up to 7 m off the ground there."""
    held = _held((90.0, 1), how="his ground")
    g, got = areas(tmp_path, [("east", 0, 0, None)], held, east=[(10, 0, 50, 20, 8.0, "walls")])
    pads = [s for s in with_pads(g, got, Dem(), 3.0, 20.0).shapes if s.kind == "pad"]
    assert [round(shapely.Polygon(s.pts).bounds[0]) for s in pads] == [10]


def test_the_pad_level_rows_count_a_planted_bad_ground():
    """(7) ``author_pad_level`` counts a shift of its own, two pads over one
    place, a level off his ground and a pad taken back; ``author_pad_off_survey``
    lists a level a storey off the survey and one few agree on."""
    import pathlib
    import sys
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "tools"))
    from check_grade_lib.families.author_pad_level import check_author_pad_level
    good = {"level": 100.0, "contact": [0.9, 40, 99.8, 100.4], "survey": 100.5, "ll": [1.0, 2.0],
            "own_shift": False, "clash": 0.0, "m2": 900, "models": 1, "outside": 0, "in_other": 0}
    bad = [dict(good, own_shift=True), dict(good, clash=1.2), dict(good, level=98.0),
           dict(good, survey=104.0), dict(good, contact=[0.2, 40, 99.8, 100.4]),
           dict(good, level=None)]
    rec = {"pads": [good, *bad], "storey_m": 3.0,
           "notes": ["authored_ground_no_pad: building1 meets the file at 1.00 and 2.00 m, 9 m "
                     "apart, at 1.000000,2.000000: no flat pad there"]}
    hard, report = check_author_pad_level(rec, True), check_author_pad_level(rec, False)
    assert sorted(v.reading for v in hard) == ["a", "b", "c", "d"]
    assert sorted(v.reading for v in report) == ["few_agree", "off_survey"]
    assert check_author_pad_level(None, True) == []


def test_a_floor_on_two_patches_is_one_pad(tmp_path):
    """A model whose floor at the level lies on two patches 20 m apart is
    drawn at one level: one pad over both, not one patch and nothing."""
    g, got = areas(tmp_path, [("split", 0, 0, None)], his(_box(-20, -30, -1, 10, 90.0)),
                   split=[(0, 0, 20, 20, 0.0), (40, 0, 60, 20, 0.0)])
    (a,) = got
    assert a.stands.area == pytest.approx(800.0, rel=0.2) and a.level == 90.0


def _held(*heights, how):
    """No ground of his, and halls side by side at ``(height, group)``."""
    return dataclasses.replace(his(), placed=tuple(
        Placed("a", (k,), "hall.obj", 0.0, 0.0, (40.0 * k, 0.0), z, 0.0, 45.0, (40.0 * k, 0.0),
               0.0, False, 0.0, how, group) for k, (z, group) in enumerate(heights)))


def test_two_buildings_wall_to_wall_on_two_levels_have_a_pad_each(tmp_path):
    """A pier at his apron and a garage at his road, wall to wall, are one
    patch of the grid: each has a pad at its own level, none over another, and
    so has the hall of another structure beside them."""
    rows = [("hall", 40 * k, 0, None) for k in range(3)]
    g, got = areas(tmp_path, rows, _held((106.0, 1), (100.0, 1), (100.0, 2), how="his ground"),
                   hall=HALL)
    assert sorted((a.level, a.structure) for a in got) == [(100.0, 1), (100.0, 2), (106.0, 1)]
    assert [a.stands.area for a in got] == pytest.approx([800.0] * 3, rel=0.15)
    flat = with_pads(g, got, Dem(), 3.0, 20.0)
    assert [p["clash"] for p in flat.pads] == [0.0] * 3


def test_a_pad_round_another_leaves_it_its_ground(tmp_path):
    """A hall in the court of another, 6 m under it: the outer pad has a hole
    there (a shape has one ring: it is cut in two), no pad lies over another."""
    ring = [(0, 0, 60, 10, 0.0), (0, 50, 60, 60, 0.0), (0, 10, 10, 50, 0.0), (50, 10, 60, 50, 0.0)]
    rows = [("ring", 0, 0, None), ("mid", 20, -20, None)]
    g, got = areas(tmp_path, rows, _held((106.0, 1), (100.0, 1), how="his ground"),
                   ring=ring, mid=[(0, 0, 20, 20, 0.0)])
    flat = with_pads(g, got, Dem(), 3.0, 20.0)
    assert sorted(p["level"] for p in flat.pads) == [100.0, 106.0]
    assert [p["clash"] for p in flat.pads] == [0.0, 0.0]


def test_a_group_with_no_height_of_his_stands_on_a_pad_of_ours(tmp_path):
    """Two halls whose height was only found, on one level: nothing of his
    says it, so their pad is ours, at the level of what it fronts; found on
    two levels, each keeps its own."""
    rows = [("hall", 0, 0, None), ("hall", 40, 0, None)]
    one = areas(tmp_path, rows, _held((100.0, 1), (100.0, 1), how="his level"), hall=HALL)[1]
    two = areas(tmp_path, rows, _held((106.0, 1), (100.0, 1), how="his level"), hall=HALL)[1]
    assert [a.level for a in one] == [None] and sorted(a.level for a in two) == [100.0, 106.0]


def test_a_group_with_no_height_of_his_found_off_his_level_beside_it_has_a_pad_at_its_own(
        tmp_path):
    """Between a hall at his road and one at his apron (MEASURED KPHX's fire
    station): a hall whose height was only found stays on the pad beside it at
    that level, though the other's is a storey off; found a storey off the one
    beside it, it has a piece at its own, theirs as they were."""
    rows = [("hall", x, 0, None) for x in (0, 40, 80, 120, 200)]
    level = {}
    for found in (100.1, 104.7):
        ground = _held((found, 2), (100.0, 1), (106.0, 1), (106.0, 1), (103.0, 3), how="his level")
        ground = dataclasses.replace(ground, placed=tuple(
            p._replace(how="his ground") if p.group == 1 else p for p in ground.placed))
        g, got = areas(tmp_path, rows, ground, hall=HALL)
        level[found] = {(a.level, a.structure): round(a.stands.area / 800.0) for a in got}
        assert [p["clash"] for p in with_pads(g, got, Dem(), 3.0, 20.0).pads] == [0.0] * len(got)
    assert level == {100.1: {(100.0, 1): 2, (106.0, 1): 2, (None, 0): 1},
                     104.7: {(104.7, 2): 1, (100.0, 1): 1, (106.0, 1): 2, (None, 0): 1}}


@pytest.mark.parametrize("sunk, east, want", [(2.0, True, (100.0, 100.45, 100.9)),
                                              (0.5, True, (101.0,) * 3),
                                              (2.0, False, (101.0,) * 3)])
def test_a_pad_between_his_ramp_and_his_level_runs_from_one_to_the_other(sunk, east, want):
    """KPHX 33.431547,-112.036431: a track's pad 1.1 m over the top of his ramp
    to it was a step in the rail; under a model with no depth, or with nothing
    of his on its other side, it stays level."""
    from auto_patch_v2.airport.underside_grid import _between
    ground = his(_box(0, 0, 10, 10, 97.0, 100.0), *[_box(60, 0, 80, 10, 100.9)][:east]).ground()
    xy = np.array([(10, 5), (35, 5), (60, 5)], float)
    got = _between((ground, shapely.STRtree([s.polygon for s in ground])), 7, xy,
                   shapely.box(10, 0, 60, 10), 101.0, sunk)
    assert got == pytest.approx(want, abs=0.02)


def _trench(tmp_path, *shapes, ways=(), more=(), survey=106.0):
    """A trench along x between two walls 60 m apart, 6 m deep in a ``survey`` at 106;
    the pads of ours in it are 10 m wide, along its middle."""
    from types import SimpleNamespace as N

    from auto_patch_v2.airport.authored_ground import Models
    from auto_patch_v2.law import Law
    from auto_patch_v2.model.airport import OsmWay
    model(tmp_path / "wall.obj", (-100, -0.5, 100, 0.5, 6.0, "walls"))
    model(tmp_path / "column.obj", (-1, -1, 1, 1, 6.0, "walls"))
    rows = [("wall", 0.0, 30.0), ("wall", 0.0, -30.0), *more]
    model(tmp_path / "spur.obj", (-0.9, 0, 0.9, 60, 6.0, "walls"))
    v = ((0, 0, 0), (1e-16, 6, 0), (0, 6, 0))                  # (upright, no width in plan)
    (tmp_path / "needle.obj").write_text("\n".join([
        "I", "800", "OBJ", "", "POINT_COUNTS 3 0 0 3",
        *(f"VT {x} {y} {z} 0 1 0 0 0" for x, y, z in v),
        *(f"IDX {i}" for i in range(3)), "TRIS 0 3"]) + "\n", encoding="utf-8", newline="\n")
    names = ["wall", "column", "spur", "needle"]
    dump = "\n".join([*(f"OBJECT_DEF {n}.obj" for n in names), *(
        f"OBJECT {names.index(n)} {e} {no} 0" for n, e, no in rows)])
    pad = Shape("pad", 1, 1, ((-90.0, -5.0), (90.0, -5.0), (90.0, 5.0), (-90.0, 5.0)),
                (100.0,) * 4)
    ground = Ground("", "", "", (pad, *shapes), {}, outlines=(), added=frozenset({1}),
                    placed=tuple(Placed("a", (k,), n, 0.0, 0.0, (e, no), 100.0, 0.0, 200.0,
                                        (e, no), 0.0, True, 0.0, "fixed", 0)
                                 for k, (n, e, no) in enumerate(rows)))
    ways = tuple(OsmWay(-k, "airport_small_roads", pts, False, tags)
                 for k, (pts, tags) in enumerate(ways, start=1))
    dem = N(z_many=survey if callable(survey) else lambda x, y: np.full(np.shape(x), survey))
    models = Models(ground, str(tmp_path), {"a": dump}, lambda lon, lat: (lon, lat))
    law = Law.for_airport("TEST")
    ground, line = among(on_roads(ground, ways, dem, law), models, dem, law)
    return ground, ways_off(ground, ways), line


ALONG = (((-300.0, 0.0), (300.0, 0.0)), {"highway": "service"})


def test_a_pad_is_a_bridge_s_way_by_the_end_nearest_it():
    """KPHX 33.434463,-112.011364: a high bridge that lands on a complex made every pad of
    it, 2 km off and level with the road's own bridge, a road and no anchor of the apron."""
    from types import SimpleNamespace as N

    from auto_patch_v2.law import Law

    def pad(n, e, z):
        return Shape("pad", 1, n, ((e, 0.0), (e + 9, 0.0), (e + 9, 9.0), (e, 9.0)), (z,) * 4)

    def end(n, e, z):
        return Shape("bridge end", 1, n, ((e, 0.0), (e, 9.0)), (z, z))
    ground = Ground("", "", "", (pad(1, 20.0, 100.0), pad(2, 60.0, 105.5), pad(3, 2000.0, 105.5)),
                    {}, added=frozenset({1, 2, 3}), bridge_ends=(end(4, 0.0, 106.0),
                                                                 end(5, 2100.0, 112.0)))
    dem = N(z_many=lambda x, y: np.full(np.shape(x), 105.0))
    assert on_roads(ground, (), dem, Law.for_airport("TEST")).roads == {1, 3}


def test_the_ground_between_the_walls_of_a_trench_is_its_floor(tmp_path):
    """RULINGS 2026-12-24b: flat to the foot of each wall at the pads' level,
    nothing behind a wall or between the two faces of one that runs off from it, and a
    column in it hides no ground."""
    g, _ways, line = _trench(tmp_path, ways=[ALONG], more=[
        ("column", 0.0, 15.0), ("spur", 40.0, 26.0)])
    new = [s for s in g.ground() if s.n != 1]
    assert line and new and {z for s in g.ground() for z in s.z} == {100.0}
    assert {s.n for s in new} | {1} == g.roads == g.added
    floor = shapely.union_all([s.polygon for s in g.ground()])
    assert floor.buffer(1.0).covers(shapely.box(-88.0, -29.0, 88.0, 29.0))
    assert shapely.box(-150.0, -32.0, 150.0, 32.0).covers(floor)
    assert sum(s.polygon.area for s in g.ground()) == pytest.approx(floor.area, rel=1e-3)


def test_a_wall_seen_on_its_end_draws_no_ditch_from_a_platform(tmp_path):
    """LGAV 37.934747,23.942090: past the mouth of a trench the walls of a bridge run on in line
    with its platform, and two ditches were dug from the platform's end to theirs, 40 m of
    level ground each.  A wall across the way still ends the floor, and a gap between two
    platforms of one level is floor, however narrow they are."""
    def floor(*shapes, **more):
        return shapely.union_all([s.polygon for s in _trench(
            tmp_path, *shapes, ways=[ALONG], **more)[0].ground()])
    plain, past = floor(), shapely.box(105.0, -40.0, 124.0, 40.0)
    bridge = floor(more=[("wall", 230.0, 4.0), ("wall", 230.0, -4.0)])
    assert bridge.intersection(past).area == plain.intersection(past).area == 0.0
    assert bridge.symmetric_difference(plain).area < 20.0       # (the rest of the trench stays)
    across = floor(more=[("spur", 125.0, 60.0), ("spur", 125.0, 0.0)])
    assert across.covers(shapely.box(105.0, -4.0, 123.0, 4.0))
    ends = np.zeros((60, 20), bool)
    ends[5:20, 8:12] = ends[40:55, 8:12] = True
    none = np.zeros_like(ends)
    assert UG._sight(ends, none, none, 48.0)[20:40, 8:12].all()


def test_a_face_of_no_width_in_plan_is_no_wall(tmp_path):
    """LSGL 1.0.651: a needle of a model came to two equal ends once placed, and GEOS
    refused it as a line: the airport had no patch."""
    plain, needle = (_trench(tmp_path, ways=[ALONG], more=more)[0] for more in (
        [], [("needle", 15.0, 10.0)]))
    assert needle.shapes == plain.shapes and len(plain.shapes) > 1


def test_no_mapped_road_or_rail_lies_in_a_trench(tmp_path):
    """Each way ends at the trench and goes on past it as a road of its own; a bridge, a bore
    and what is no road or railway stay as they are."""
    across = ((0.0, -80.0), (0.0, 80.0))
    g, ways, _line = _trench(tmp_path, ways=[
        ALONG, (across, {"railway": "rail"}), (across, {"highway": "service", "bridge": "yes"}),
        (across, {"railway": "rail", "tunnel": "yes"}), (across, {"barrier": "fence"})])
    floor = shapely.union_all([s.polygon for s in g.ground()])
    lines = [shapely.LineString(w.points) for w in ways]
    assert [w.tags for w in ways[:4:2]] == [w.tags for w in ways[1:4:2]] and len(ways) == 7
    assert [w.id for w in ways if w.id in range(-5, 0)] == [-1, -2, -3, -4, -5]
    assert len({w.id for w in ways}) == 7           # each piece under its own number
    assert all(ln.intersection(floor).length < 1.2 for ln in lines[:4])
    assert all(ln.length == pytest.approx(160.0) for ln in lines[4:])


def test_a_mapped_road_over_the_wall_of_a_trench_takes_nothing_from_it(tmp_path):
    """KPHX 33.434733,-112.007094: the street up to a garage's bridge deck crosses the
    wall of the trench below, so it ends outside; the one along comes in at its mouth."""
    g, ways, _line = _trench(tmp_path, ways=[
        ALONG, (((0.0, -80.0), (0.0, 80.0)), {"highway": "service"})])
    floor = shapely.union_all([s.polygon for s in g.ground()])
    inside = [shapely.LineString(w.points).intersection(floor).length for w in ways]
    assert inside[:2] == pytest.approx([1.0, 1.0], abs=0.2) and max(inside[2:]) < 0.2


@pytest.mark.parametrize("walled", [True, False])
def test_a_street_up_to_his_wall_beside_a_ramp_does_not_open_it(tmp_path, walled):
    """KPHX 33.434605,-112.006138: the street to a bridge over his ramp ran one station in
    through his wall, and the wall stood open there, a step of 1 m in the road."""
    ramp = Shape("floor", 1, 2, ((0.0, 60.0), (50.0, 60.0), (50.0, 70.0), (0.0, 70.0)),
                 (100.0, 106.0, 106.0, 100.0), cls="ramp", author_shape=2)
    wall = Shape("wall", 1, 3, ((0.0, 70.0), (50.0, 70.0)), (106.0,) * 2, z2=(100.0,) * 2)
    g, _ways, _line = _trench(tmp_path, ramp, *[wall][:walled], ways=[ALONG])
    from auto_patch_v2.model.airport import OsmWay
    street = OsmWay(-9, "airport_small_roads", ((25.0, 120.0), (25.0, 65.0)), False,
                    {"highway": "service"})
    (got,) = ways_off(dataclasses.replace(g, between=frozenset({ramp.key})), (street,))
    assert (shapely.LineString(got.points).intersection(ramp.polygon).length > 0.5) is not walled


@pytest.mark.parametrize("kind", ["floor", "pad"])
def test_a_road_mapped_along_a_sloped_floor_of_a_trench_is_not_on_it(tmp_path, kind):
    """LFLL 45.70053,5.07270: a railway's floor climbs out of its trench, and a farm track
    mapped beside it took 200 m of it away.  (A level of ours beside a trench is none of it.)"""
    from auto_patch_v2.model.airport import OsmWay
    g, _ways, _line = _trench(tmp_path, ways=[ALONG])
    x0, y0, x1, y1 = shapely.union_all([s.polygon for s in g.ground() if s.n in g.levels]).bounds
    low = min(s.z[0] for s in g.ground() if s.n in g.levels)
    up = Shape(kind, 1, 900, ((x1, y0), (x1 + 60.0, y0), (x1 + 60.0, y1), (x1, y1)),
               (low, low + 4.0, low + 4.0, low) if kind == "floor" else (low + 2.0,) * 4)
    g = dataclasses.replace(g, shapes=(*g.shapes, up), added=g.added | {900},
                            roads=g.roads | {900})
    y = 0.5 * (y0 + y1)
    road = OsmWay(-9, "airport_small_roads", ((x1 + 5.0, y), (x1 + 120.0, y)), False,
                  {"highway": "track"})
    on_it = sum(shapely.LineString(w.points).intersection(up.polygon).length
                for w in ways_off(g, (road,)))
    assert (on_it < 1.5) is (kind == "floor")


def test_a_slab_of_his_past_the_wall_of_a_trench_is_no_limit_for_the_ground_there(tmp_path):
    """KPHX 33.434733,-112.007094: the foot of a garage's bridge deck, past the wall, drew
    the apron down 3.6 m; a slope of his past a wall that climbs a storey keeps its own."""
    def deck(n, x, y, z):
        pts = ((x, y), (x + 10.0, y), (x + 10.0, y + 6.0), (x, y + 6.0))
        return Shape("deck", 1, n, pts, (z + 0.3,) * 4, z2=(z,) * 4, derived=True)
    slope = [deck(20 + k, 50.0, 28.0 + 6.0 * k, 100.5 + 0.5 * k)
             for k in range(8)]
    g, _ways, _line = _trench(tmp_path, deck(10, 0.0, 30.0, 100.5), *slope, ways=[ALONG])
    assert {s.n for s in g.limits()} == {s.n for s in slope}


def test_his_ramp_in_a_trench_keeps_its_slope_and_ground_at_the_survey_is_no_trench(tmp_path):
    """What he drew is never floor of ours; a level less than a storey under the
    survey has none round it (KMRY's terminal; KPHX's station 8 m over it)."""
    ramp = Shape("floor", 1, 2, ((0.0, 10.0), (50.0, 10.0), (50.0, 20.0), (0.0, 20.0)),
                 (100.0, 106.0, 106.0, 100.0), cls="ramp", author_shape=2)
    g, _ways, line = _trench(tmp_path, ramp, ways=[ALONG])
    ours = shapely.union_all([s.polygon for s in g.ground() if s.n != 2])
    assert line and ours.intersection(ramp.polygon).area < 1.0
    assert next(s for s in g.ground() if s.n == 2) == ramp
    whole = _trench(tmp_path, ways=[ALONG])[0].ground()
    for survey, ways in ((106.0, ()), (102.0, [ALONG]), (92.0, [ALONG])):
        g, _ways, line = _trench(tmp_path, ways=ways, survey=survey)
        assert bool(line) == bool(g.levels) == bool(g.roads) == (survey == 106.0)
        assert [s.pts for s in g.ground()] == [s.pts for s in whole][:None if line else 1]


def test_a_trench_the_survey_reads_is_told_by_the_ground_behind_its_walls(tmp_path):
    """KPHX: the survey sees the road between the terminals, so the pads under them have
    it on their own level; the edge that counts is that of all the ground between."""
    def survey(x, y):
        return np.where(np.abs(y) < 30.0, 100.0, 106.0)
    seen = _trench(tmp_path, ways=[ALONG], survey=survey)[0]
    whole = _trench(tmp_path, ways=[ALONG])[0]
    assert seen.levels and [s.pts for s in seen.ground()] == [s.pts for s in whole.ground()]


@pytest.mark.parametrize("foot, held", [(0.0, True), (1.9, True), (2.1, False)])
def test_a_wall_stands_on_the_level_its_foot_comes_down_to(foot, held):
    """KPHX: a trench's wall drawn as a base and what stands on it, its foot on a
    verge 0.7 m up; what hangs a wall's height over the floor is an opening."""
    from auto_patch_v2.airport.underside_grid import _stands
    q = np.array([[2.5, 0.0, 2.5, 9.0, 100.0 + foot, 101.0 + foot],
                  [2.5, 0.0, 2.5, 9.0, 101.0 + foot, 106.0]])
    got = _stands(q, 100.0, 2.0, np.zeros(2), (6, 9))
    assert got.any() == held and not got[[0, 1, 3, 4, 5]].any()


def test_a_model_of_the_file_s_height_that_moves_alone_has_a_pad_at_the_level_it_stands_on(
        tmp_path):
    """KMRY 36.591421,-121.856698: the arrestor bed at a runway's end, its base 0.8 m
    under the model's zero and its blocks on it.  With others in its complex those
    hold it."""
    model(tmp_path / "bed.obj", (0, 0, 60, 40, -0.8), *(
        (x, 0, x + 4, 40, 0.0) for x in range(0, 60, 8)))
    dump = "OBJECT_DEF bed.obj\nOBJECT_MSL 0 300 0 95 0"

    def placed(group):
        return Placed("a", (0,), "bed.obj", 0.0, 0.0, (300.0, 0.0), 95.0, -0.8, 60.0,
                      (300.0, 0.0), 0.0, True, 0.0, "fixed", group)
    for mates, z in ((0, 94.2), (1, None)):
        g = Ground("", "", "", (), {}, outlines=(), placed=(placed(3), *[
            placed(3)._replace(dsf="b")] * mates))
        got = undersides_of(str(tmp_path), {"a": dump}, g, lambda a, b: (a, b), 5.0, 3.0)
        assert [(a.structure, round(a.level, 2)) for a in got] == ([(3, z)] if z else [])


@pytest.mark.parametrize("plain, cut", [(107.0, True), (101.0, False)])
def test_our_ground_stays_under_a_track_that_came_down(tmp_path, plain, cut):
    """KPHX 33.435300,-112.028907: a rail in a walled trench drawn 3 m deep in a plain 7 m over
    the survey, no ground of his under it; with its station down on the ground the
    rail lay 4.2 m in ours (owner RULINGS 2026-12-25b).  What stays near where he drew
    it is as it was (the terminals)."""
    from auto_patch_v2.airport.authored_ground import Models
    from auto_patch_v2.law import Law
    model(tmp_path / "rail.obj", (0, 0, 200, 10, -3.0), (0, 0, 60, 10, 6.0))
    model(tmp_path / "on.obj", (0, 0, 600, 10, 6.0))
    dump = "OBJECT_DEF rail.obj\nOBJECT_DEF on.obj\nOBJECT 0 50 0 0\nOBJECT 1 250 0 0"
    yard = Shape("pad", 1, 1, ((-50.0, -20.0), (50.0, -20.0), (50.0, 20.0), (-50.0, 20.0)),
                 (plain,) * 4)
    placed = tuple(Placed("a", (k,), n, 0.0, 0.0, (e, 0.0), plain, 0.0, 200.0, (e, 0.0), 0.0,
                          True, 0.0, "fixed", 1) for k, (n, e) in enumerate(
                              (("rail.obj", 50.0), ("on.obj", 250.0))))
    x, y = np.meshgrid(np.arange(300), np.arange(5), indexing="ij")
    bend = Bend(1, (250.0, -10.0), 2.0, np.c_[x.ravel(), y.ravel()], 1, (),
                ((250.0, -5.0, 1), (850.0, -5.0, 1)), (), ((250.0, -5.0, 0),))
    ground = Ground("", "", "", (yard,), {}, outlines=(), placed=placed, tracks=(bend,))
    models = Models(ground, str(tmp_path), {"a": dump}, lambda lon, lat: (lon, lat))
    law = Law.for_airport("TEST")
    got, line = under_tracks(ground, models, Dem(), law)
    new = [s for s in got.shapes if s.n != 1]
    if not cut:
        assert got is ground and line == ""
        return
    s, = new
    assert (s.kind, s.cls, s.structure, s.key in got.between) == ("floor", "cut", 1, True)
    assert np.allclose(s.z, plain - 3.3) and "authored_track_cut" in line
    # (our wall is behind his, 1 m, and a cell of the grid round it; a lot keeps its surface)
    assert s.polygon.symmetric_difference(shapely.box(49, -11, 251, 1)).area < 250.0
    lot = SimpleNamespace(outer=((150, -30), (300, -30), (300, -5), (150, -5)), holes=())
    short = SimpleNamespace(outer=lot.outer[:2], holes=())  # apt.dat holds such rings (KMRY)
    s, = (s for s in under_tracks(ground, models, Dem(), law, [lot, short])[0].shapes if s.n != 1)
    assert s.polygon.intersection(shapely.Polygon(lot.outer)).area < 1e-3
    assert under_tracks(dataclasses.replace(ground, tracks=()), models, Dem(), law)[1] == ""
    # a level pad of ours the track comes down into gives way to it, never one it stays over
    own = Shape("pad", 1, 2, ((120.0, -30.0), (180.0, -30.0), (180.0, 20.0), (120.0, 20.0)),
                (plain - 1.0,) * 4)
    for at, gives in ((own, True), (dataclasses.replace(own, z=(plain - 5.0,) * 4), False)):
        g = dataclasses.replace(ground, shapes=(yard, at), added=frozenset({2}),
                                pads=({"n": [2]},))
        got = under_tracks(g, models, Dem(), law)[0]
        cut = shapely.union_all([s.polygon for s in got.shapes if s.cls == "cut"])
        left = [s for s in got.shapes if s.n in got.added]
        assert cut.contains(shapely.box(125, -9, 175, -1)) is gives
        assert (at in got.shapes) is not gives and sorted(got.pads[0]["n"]) == sorted(
            s.n for s in left)
        assert left and {z for s in left for z in s.z} == {at.z[0]}
        assert not gives or all(s.polygon.intersection(cut).area < 1.0 for s in left)


@pytest.mark.parametrize("over", [None, 0.5])
def test_a_model_whose_height_we_took_is_recorded_with_its_row(tmp_path, over):
    """One model of three files, a glass pane that keeps nothing down among them, at the
    survey at its origin and what its rows add; a row at a height of the file's, one turned
    another way and one that keeps nothing of ours down are not of it."""
    class Hill:
        def z_many(self, x, y):
            return np.where(np.asarray(x) > 25.0, 107.0, 100.0)
    slabs = [(0, 0, 10, 10, 0.0), (0, 0, 60, 10, 6.0)]
    for n in ("deck", "rail"):
        model(tmp_path / f"{n}.obj", *slabs)
    model(tmp_path / "pane.obj", (0, 0, 2, 2, 7.0))
    row = "OBJECT {} 0 0 0" if over is None else f"OBJECT_AGL {{}} 0 0 {over} 0"
    dump = "\n".join([*(f"OBJECT_DEF {n}.obj" for n in ("deck", "rail", "pane")),
                      "OBJECT_MSL 0 0 0 106 0", *(row.format(k) for k in range(3)),
                      row.format(2)[:-1] + "90"])
    ground = Ground("", "", "", (), {}, outlines=())
    got = undersides_of(str(tmp_path), {"a": dump}, ground, lambda lon, lat: (lon, lat), 5.0, 3.0)
    g = with_pads(ground, got, Hill(), 3.0, 20.0)
    assert {q[:2] for q in g.assumed} == {("a", (1, 2, 3))}
    assert {q[2:5] for q in g.assumed} == {(0.0, 0.0, 100.0 + (over or 0.0))}
    assert set(g.assumed[0][5]) <= {s.n for s in g.limits()}
    # a car of it drives a path the converter laid on the terrain: it stays there, whole
    (tmp_path / "pane_rt_0123456789.obj").write_bytes((tmp_path / "pane.obj").read_bytes())
    train = undersides_of(str(tmp_path), {"a": dump.replace("pane.obj", "pane_rt_0123456789.obj")},
                          ground, lambda lon, lat: (lon, lat), 5.0, 3.0)
    assert with_pads(ground, train, Hill(), 3.0, 20.0).assumed == ()
    # (on flat ground only the slab of a row 0.5 m up is near it)
    assert bool(with_pads(ground, got, Dem(), 3.0, 20.0).assumed) is (over is not None)


def test_a_line_of_fences_alone_is_no_area_and_beside_a_body_it_changes_nothing(tmp_path):
    """KPHX 33.436725,-112.005223: barriers beside his ground, 2 m lower, had a pad at it;
    a line that closes on a hall stays on the hall's patch, its level and plan as they were."""
    model(tmp_path / "wall.obj", (0, 0, 17, 0.3, 0.8, "walls"))
    model(tmp_path / "hall.obj", *HALL)
    dump = "\n".join(["OBJECT_DEF wall.obj", "OBJECT_DEF hall.obj", "OBJECT 1 100 0 0"]
                     + [f"OBJECT 0 {e} {2 * k} 0" for e in (0, 141) for k in range(12)])
    his = tuple(shapely.box(-10, -30, 17, -1).exterior.coords)[:-1]
    ground = Ground("", "", "", (Shape("pad", 2, 1, his, (98.0,) * 4),), {})

    def at(rows):
        return sorted(undersides_of(str(tmp_path), {"a": dump}, ground, lambda a, b: (a, b),
                                    5.0, 3.0,
                                    {("a", k) for k in rows}), key=lambda a: a.origins[:, 0].min())
    pit, hall = at(())
    assert (pit.level, len(pit.origins), len(hall.origins)) == (98.0, 12, 13)
    got, = at(range(1, 25))
    assert repr(got) == repr(hall) and repr(at(range(13, 25))) == repr([pit, hall])


@pytest.mark.parametrize("what", [
    "a garage", "a road along it", "a road between the columns", "on the paving",
    "beside ground of his", "the pad is lower", "most columns end lower", "a track past them"])
def test_a_model_on_columns_stands_on_the_pad_beside_it(tmp_path, what):
    """KPHX 33.434814,-111.983932: a garage of 2 ha hung over the lot, a pad of ours at its
    columns' feet under its stairs alone.  Not where a road passes between them, on the paving
    (a pier of its terminal), beside ground its author shaped, or under a track that has a
    few such columns at one end."""
    from auto_patch_v2.airport.authored_ground import Models
    from auto_patch_v2.law import Law
    from auto_patch_v2.model.airport import OsmWay
    at = [(e, n) for e in range(-30, 31, 15) for n in range(-20, 21, 20)]
    drawn = -2.0 if what == "most columns end lower" else 0.0
    slab = (-32, -22, 400 if what == "a track past them" else 32, 22, 4.0)
    model(tmp_path / "garage.obj", slab, *(
        (e - 0.5, -n - 0.5, e + 0.5, -n + 0.5, 3.9, 0.0 if k < 5 else drawn)
        for k, (e, n) in enumerate(at)))
    pad = Shape("pad", 7, 1, ((-45.0, -5.0), (-30.8, -5.0), (-30.8, 5.0), (-45.0, 5.0)),
                (98.0 if what == "the pad is lower" else 100.0,) * 4)
    ground = Ground("", "", "", (pad,), {}, outlines=(), placed=(Placed(
        "a", (0,), "garage.obj", 0.0, 0.0, (0.0, 0.0), 100.0, 0.0, 64.0, (0.0, 0.0), 0.0,
        False, 0.0, "his level", 7),),
        added=frozenset() if what == "beside ground of his" else frozenset({1}))
    dump = "OBJECT_DEF garage.obj\n\nOBJECT 0 0 0 0"
    models = Models(ground, str(tmp_path), {"a": dump}, lambda lon, lat: (lon, lat))
    e = {"a road along it": -33.0, "a road between the columns": -7.0}.get(what)
    ways = () if e is None else (OsmWay(-1, "airport_small_roads", (
        (e, -80.0), (e, 80.0)), False, {"highway": "service"}),)
    paved = [SimpleNamespace(outer=((-90, -90), (90, -90), (90, 90), (-90, 90)), holes=())][
        :what == "on the paving"]
    got, line = on_columns(ground, models, ways, Law.for_airport("TEST"), paved)
    new = [s for s in got.shapes if s.n != 1]
    if what not in ("a garage", "a road along it"):
        assert got is ground and line == ""
        return
    assert {(s.kind, s.structure, *s.z[:1]) for s in new} == {("pad", 7, 100.0)}
    assert got.added == {s.n for s in got.shapes} and "authored_columns" in line
    under = shapely.union_all([s.polygon for s in new])
    # (a wall's strip further than the columns' own feet; the grid's cells are 1 m)
    whole = shapely.union(under, pad.polygon)
    assert whole.covers(shapely.box(-32, -22, 32, 22))
    assert under.within(shapely.box(-36, -26, 36, 26))
    assert under.intersection(pad.polygon).area < 1e-6


@pytest.mark.parametrize("why, one", [
    ("several pads", True), ("a corner on the apron", True),
    ("on a lot no taxi route crosses", True), ("on paving a taxi route crosses", False),
    ("one pad", False), ("mostly on the apron", False), ("a pad at his level", False),
    ("a second pad too small to stand on", False)])
def test_models_on_several_pads_have_them_at_one_level(why, one):
    """KPHX 33.425222,-112.012716: one rigid model over seven pads of ours, each at the
    level of its own road, 1.3 m apart."""
    def pad(n, x, wide=20.0, z=()):
        return Shape("pad", -1, n, ((x, 0.0), (x + wide, 0.0), (x + wide, 20.0), (x, 20.0)), z)

    his = 103.0 if why == "a pad at his level" else None
    pads = [pad(4, 0.0, z=() if his is None else (his,) * 4)]
    if why != "one pad":
        pads.append(pad(5, 60.0, 4.0 if "too small" in why else 20.0))
    wide = {"a corner on the apron": 5.0, "mostly on the apron": 75.0}.get(why, 0.0)
    apron = shapely.box(0.0, -50.0, wide, 50.0) if wide else shapely.Polygon()
    g = Ground("", "", "", (Shape("floor", 3, 1, ((400.0, 0.0), (420.0, 0.0), (420.0, 9.0)),
                                  (99.0,) * 3), *pads), {},
               pads=({"n": [s.n for s in pads], "level": his, "survey": 101.5,
                      "own_shift": False, "xy": (0.0, 0.0)},))
    lot = SimpleNamespace(outer=((0.0, -50.0), (75.0, -50.0), (75.0, 50.0), (0.0, 50.0)), holes=())
    y = 40.0 if why == "on paving a taxi route crosses" else 500.0
    got, line = one_level(g, apron, [lot] if "taxi" in why else [],
                          [shapely.LineString([(-9.0, y), (90.0, y)])])
    assert bool(line) == one
    if not one:
        assert got is g
        return
    level = [s for s in got.shapes if s.kind == "pad" and s.z]
    assert {s.structure for s in level} == {4} and {z for s in level for z in s.z} == {101.5}
    assert {s.n for s in level} == got.added and got.pads[0]["level"] == 101.5
    # (what aircraft use is never cut for it, and a pad at a level is no footprint of ours)
    assert not any(s.polygon.intersection(apron).area for s in level)
    assert sum(s.polygon.area for s in level) == pytest.approx(
        800.0 - 20.0 * wide)
    assert not buildings(got, [])


@pytest.mark.parametrize("why, led", [
    ("its own area", True), ("its origin on the other", True), ("another origin", False),
    ("none laid", False), ("too small to stand on", False), ("on a lot of ours", False)])
def test_a_pad_past_our_ground_follows_the_one_its_model_stands_on(why, led):
    """KPHX 33.432919,-111.986505: one rigid model from a hangar to a toll plaza 140 m past
    the airport's boundary, 1 m over the ground there: at the hangar pad's level as solved."""
    from auto_patch_v2.airport.underside_grid import with_lead
    from auto_patch_v2.constraints.agp_level import restand
    from auto_patch_v2.model.constraints import ConstraintSet, Pin, Source

    def box(x, wide):
        return ((x, 0.0), (x + wide, 0.0), (x + wide, 20.0), (x, 20.0))

    def rec(n, survey=101.5, other=0):
        return {"n": n, "level": None, "survey": survey, "in_other": other, "models": 1,
                "own_shift": False, "xy": (0.0, 0.0)}
    far = Shape("pad", -1, 5, box(200.0, 3.0 if "small" in why else 20.0), ())
    apart = "origin" in why
    g = Ground("", "", "", (Shape("pad", -1, 4, box(0.0, 60.0), ()), far), {}, pads=(
        rec([4]), rec([5], 101.5 if "other" in why.split()[-1] else 99.0, 1)) if apart
        else (rec([4, 5]),))
    dem = SimpleNamespace(z_many=lambda x, y: np.full(len(x), 101.0))
    laid = [("apron" if why == "none laid" else "building", shapely.Polygon(box(0.0, 60.0)))]
    if "lot" in why:
        laid.append(("groundside_pavement", shapely.Polygon(box(195.0, 40.0))))
    got, line = with_lead(g, laid, dem)
    assert bool(line) == led
    if not led:
        assert got is g
        return
    s, = (q for q in got.shapes if q.z)
    assert s.polygon.equals(far.polygon) and set(s.z) == {101.0} and s.blend_m
    assert {s.n} == got.added and got.pads[-1]["lead"] and got.pads[0]["n"] == [4]
    # (as solved, the hangar's pad is at 102.3: the plaza's goes up to it, pin and all)
    corners = dict(enumerate(box(0.0, 60.0)))
    pm = SimpleNamespace(
        authored_ground=got, vertices={v: SimpleNamespace(xy=q) for v, q in corners.items()},
        faces={0: SimpleNamespace(id=0, ring=(), holes=(), role="building", ref="building1")},
        ring_vertices=lambda _r: list(corners))
    cs = ConstraintSet(pins=(Pin(9, 100.8, Source("object_floor", "p", (
        f"object_floor:ag{s.structure}.{s.n}", "x"))),))
    moved, by = restand(pm, cs, dict.fromkeys(corners, 102.3))
    assert by == {s.structure: 1.5} and moved.pins[0].z == pytest.approx(102.3)


def test_a_ramp_between_its_walls_is_a_floor_of_its_own_down_to_its_yard():
    """KMSO 46.919811,-114.084779: a hall at the zero, beside it a ramp 53 m long down to a
    yard at -4, walls on both sides: read as one floor, ramp and yard lay at their middle,
    3 m under the ramp's head and 1 m over the yard's floor.  A floor no steeper than a car
    lot stays one level, and so does a slab of a few metres."""
    from auto_patch_v2.airport.underside_grid import drawn_low, floor_pads, floors_of

    def quad(a, b, c, d):
        return [(a, b, c), (a, c, d)]

    def slab(x0, z0, x1, z1, near, far):
        return quad((x0, near, z0), (x1, near, z0), (x1, far, z1), (x0, far, z1))

    def built(foot, long=53.0):
        end = 20.0 + long
        t = slab(-40, 0, -1, 90, 0.0, 0.0) + slab(0, 20, 11, end, 0.0, foot) + slab(
            0, end, 24, end + 20, foot, foot)
        for x in (0.0, 11.0):                       # (down to the slab, up to 1 m)
            t += quad((x, 0.0, 20), (x, foot, end), (x, 1.0, end), (x, 1.0, 20))
        return floors_of(np.array(t, float), lambda q: np.clip(
            (20.0 - np.asarray(q)[:, 1]) / 53.0, -1.0, 0.0) * -0.9 * foot, 3.0, 0.05)[:2]
    floors, feet = built(-4.0)
    levels = [h for _q, h in floors if not np.ndim(h)]
    (plan, ramp), = [f for f in floors if np.ndim(f[1])]
    assert sorted(levels) == [-4.0, 0.0] and plan.area == pytest.approx(11 * 53, rel=0.1)
    assert ramp[..., 2].min() == -4.0 and ramp[..., 2].max() == 0.0
    # (0.5 m under the slab he draws from the head's first metres on, at the apron's
    # level where the slab begins; and level with it where the model stands on us)
    low = drawn_low(floors, 3.0)
    assert sorted(np.min(h) for (_q, h), deep in zip(floors, low, strict=True) if not deep) == [0.0]
    pads = floor_pads(floors, feet, low, 0.5, 0.5)
    head, rest = sorted((s for s in pads if s.kind == "floor"), key=lambda s: s.polygon.area)
    run = np.array([(x, y) for x in (1.5, 5.0, 9.5) for y in np.arange(22.0, 71.5, 0.5)])
    assert rest.at(run) == pytest.approx((20.0 - run[:, 1]) * 4.0 / 53.0 - 0.5, abs=0.01)
    assert max(head.z) == 0.0 and head.polygon.bounds[3] == pytest.approx(21.3, abs=0.1)
    assert sorted(s.z[0] for s in pads if s.kind == "pad") == [-4.5, 0.0]
    assert drawn_low([(plan, -1.2), (plan, 0.0)], 3.0) == [False, False]        # (docks)
    assert not any(np.ndim(h) for _q, h in built(-2.0)[0])          # (3.8 %: a lot)
    assert not any(np.ndim(h) for _q, h in built(-0.2, 2.0)[0])     # (22 m2: a kerb)


def _slab(x0, z0, x1, z1, near, far):
    a, b, c, d = (x0, near, z0), (x1, near, z0), (x1, far, z1), (x0, far, z1)
    return [(a, b, c), (a, c, d)]


def test_ground_follows_a_basin_down_into_its_valley():
    """LFLL 45.702493,5.079625: a basin's banks drawn round its bottom are one floor, and
    with heights along its outline alone our ground lay 3.5 m over the bottom.  Each plane is
    a floor of its own, none through the model, no step between them and no ground missing.
    One that is under the model as it is stays one."""
    from auto_patch_v2.airport.underside_grid import floor_pads
    from auto_patch_v2.geom.plane_groups import inside
    from shapely.geometry import box

    def laid(deep, rim=-3.0):
        o = [(0, 0, rim), (60, 0, rim), (60, 60, rim), (0, 60, rim)]
        m = [(20, 20, deep), (40, 20, deep), (40, 40, deep), (20, 40, deep)]
        h = [(m[0], m[1], m[2]), (m[0], m[2], m[3])]
        for a in range(4):
            b = (a + 1) % 4
            h += [(o[a], o[b], m[b]), (o[a], m[b], m[a])]
        h = np.array(h, float)
        return h, [s for s in floor_pads([(box(0, 0, 60, 60), h)], np.empty((0, 3)), [True],
                                         0.5, 0.5) if s.kind == "floor"]
    h, pads = laid(-8.0)
    assert 1 < len(pads) <= 5 and sum(s.polygon.area for s in pads) == pytest.approx(3600.0)
    for s in pads:
        ours, his = inside(s, h)
        assert len(ours) and (ours - his).max() < 0.1 and (ours - his).min() > -1.05
    for a in pads:
        for b in pads:
            seam = shapely.get_coordinates(shapely.segmentize(
                a.polygon.boundary.intersection(b.polygon.boundary), 1.0))
            if a is not b and len(seam):
                assert a.at(seam) == pytest.approx(b.at(seam), abs=0.3)
    assert len(laid(-3.3)[1]) == 1


def test_a_railway_that_climbs_gently_is_no_level_floor():
    """LFLL 45.69644,5.07201: a railway in its cut climbs 4.5 m at 0.8 %, flatter than a car
    lot, and one level was read off it: its track hung 4.6 m over our ground."""
    from auto_patch_v2.airport.underside_grid import floor_pads, floors_of
    t = _slab(0, 0, 12, 300, -9.0, -9.0) + _slab(0, 300, 12, 800, -9.0, -5.0)
    floors, feet, _seen = floors_of(np.array(t, float), lambda q: np.zeros(len(q)), 3.0, 0.05)
    pads = floor_pads(floors, feet, [True] * len(floors), 0.5, 0.5)
    at = np.array([(6.0, y) for y in np.arange(5.0, 796.0, 5.0)])
    ours = np.array([min(s.at([q])[0] for s in pads if s.polygon.covers(shapely.Point(q)))
                     for q in at])
    assert ours == pytest.approx(np.interp(at[:, 1], [300, 800], [-9.0, -5.0]) - 0.5, abs=0.35)
    # (one that rises less than a storey stays one level)
    t = _slab(0, 0, 12, 300, -9.0, -9.0) + _slab(0, 300, 12, 800, -9.0, -6.5)
    assert not any(np.ndim(h) for _q, h in floors_of(
        np.array(t, float), lambda q: np.zeros(len(q)), 3.0, 0.05)[0])


def test_a_floor_that_climbs_off_the_ground_under_its_deck_is_a_bridge():
    """CYYZ 43.686323,-79.613164 (a garage's footbridge) and KMCI 39.310552,-94.703344 (a road
    up to a bridge): they climb gently from a floor on the ground, and our ground went up under
    them, mounds up to 6 m high."""
    from auto_patch_v2.airport.underside_grid import floors_of

    def ours(roof: float, y: float) -> list[float]:
        """The levels at the climb's ``y``, something drawn ``roof`` over it."""
        t = [q for up in (0.0, roof) for q in _slab(0, 0, 12, 300, up, up)
             + _slab(0, 300, 12, 800, up, up + 5.0)]
        floors, _feet, _seen = floors_of(
            np.array(t, float), lambda q: np.zeros(len(q)), 3.0, 0.05)
        return [float(np.min(h)) for q, h in floors if q.covers(shapely.Point(6.0, y))]
    assert ours(4.0, 100.0) == [0.0] and not ours(4.0, 600.0)
    # (open to the sky, what one sees stands on ground: LFLL 45.736718,5.078120)
    assert ours(0.0, 600.0)


def test_the_foundation_of_a_ramp_hung_over_the_ground_is_no_pit():
    """KMCI 39.299808,-94.718064: the pack hangs a terminal's ramp 8.5 m up, its side walls
    drawn 4 m into the ground.  All of its deck lies a storey under its zero, and is seen:
    the walls' feet were dug out with it."""
    from auto_patch_v2.airport.underside_grid import floors_of
    t = _slab(0, 0, 15, 60, -3.6, -3.6) + _walls(0, 0, 15, 60, -12.4, -3.6)
    t += _slab(15, 0, 60, 60, -8.5, -8.5)          # (the floor beside it, on the ground)
    floors, _feet, _seen = floors_of(np.array(t, float), lambda q: np.full(len(q), -8.0), 3.0,
                                     0.05, stands=-8.5)
    assert min(float(np.min(h)) for _q, h in floors) == pytest.approx(-8.5)


def test_a_cellar_is_under_the_ground_where_the_survey_is_not_where_the_pack_stands_it():
    """LFPG 49.013597,2.544319: a pack that is 13 m under the survey there, its model drawn with
    its zero on the ground: the floor of the cellar was ground, with what lies beside it."""
    from auto_patch_v2.airport.underside_grid import floors_of
    t = _walls(0, 0, 40, 40, -5.0, 8.0) + _slab(0, 0, 40, 40, -5.0, -5.0) + _slab(
        0, 0, 40, 40, 0.0, 0.0) + _slab(0, 0, 40, 40, 8.0, 8.0)
    floors, _feet, _seen = floors_of(np.array(t, float), lambda q: np.full(len(q), -0.3), 3.0,
                                     0.05, stands=-13.0)
    assert [float(np.min(h)) for _q, h in floors] == [pytest.approx(0.0)]


def test_a_bank_with_no_floor_at_its_foot_is_a_skirt_in_the_ground():
    """KMCI 39.293682,-94.692479: a yard is drawn with skirts that slope 4 m down into level
    ground, and a ditch was dug round it.  One down to a railway is a bank (LFLL
    45.721434,5.075121)."""
    from auto_patch_v2.airport.underside_grid import floors_of

    def laid(*more) -> bool:
        """Whether our ground goes down with the slope."""
        t = _slab(0, 0, 40, 40, 0.0, 0.0) + _slab(0, 40, 40, 52, 0.0, -4.3) + list(*more)
        return any(np.ndim(h) for _q, h in floors_of(np.array(t, float), lambda q: np.full(
            len(q), -0.5), 3.0, 0.05, bank=0.5)[0])
    assert not laid() and laid(_slab(0, 52, 40, 80, -4.3, -4.3))
    assert laid(_slab(0, 52, 12, 80, -9.0, -9.0))       # (the end of a slope, higher than its foot)
    assert not laid(_walls(41, 0, 45, 52, -9.0, 9.0))   # (a foundation beside it is no floor)


def test_a_cellar_s_rim_is_no_light_well():
    """KSEA 47.448439,-122.302288: a concourse is a closed box drawn 9 m down in a level apron,
    its roof a step inside its walls, and our ground was dug out by what the roof left open.
    A light well through the roof stays open (LFLL 45.720705,5.077781)."""
    from auto_patch_v2.airport.underside_grid import floors_of

    def deep(*roof) -> float:
        """The area of our ground that is down at the cellar's floor."""
        t = _walls(0, 0, 40, 60, -9.0, 13.0) + _slab(0, 0, 40, 60, -9.0, -9.0) + [
            q for r in roof for q in _slab(*r, 12.0, 12.0)]
        floors, _feet, _seen = floors_of(np.array(t, float), lambda q: np.zeros(len(q)), 3.0,
                                         0.05)
        return sum(q.area for q, h in floors if np.min(h) < -8.0)
    assert deep((0, 1.5, 38.5, 58.5)) == 0.0        # (flush with one wall: the rim is no ring)
    assert deep((1.5, 1.5, 38.5, 20), (1.5, 40, 38.5, 58.5)) == pytest.approx(37 * 20, rel=0.2)


@pytest.mark.parametrize("grade", [0.08, 0.13, 0.19])
def test_the_low_end_of_a_slope_under_a_roof_is_no_cellar_s_rim(grade):
    """CYYZ 43.687095,-79.614257, KATL 33.640984,-84.424890: the slope down into a cellar lies
    a strip wider than the roof over both.  With its low end filled as a cellar's rim is, what
    is left of it was a ramp down to nothing, a pit 3 m deep: it is filled with its slope."""
    from auto_patch_v2.airport.underside_grid import floors_of
    deep, end = -5.0, 20 + 5.0 / grade
    t = _slab(0, 0, 40, 20, 0, 0) + _slab(10, 20, 20, end, 0, deep)
    t += _slab(10, end, 20, end + 20, deep, deep) + _slab(11.5, 20, 20, end + 20, 4, 4)
    floors = floors_of(np.array(t, float), lambda q: np.zeros(len(q)), 3.0, 0.05)[0]
    assert [h for _q, h in floors if np.ndim(h)] == [] and 0.0 in [h for _q, h in floors]


def test_a_ramp_is_the_lowest_of_the_decks_over_it():
    """KATL 33.641512,-84.415051: a garage's sloping decks lie one over the other, and the
    ground under the lowest went up to any of them.  The deck over it may reach past it."""
    from auto_patch_v2.airport.underside_grid import floor_pads, floors_of
    t = _slab(-30, 0, 0, 40, 0.0, 0.0) + _slab(0, 0, 20, 40, -1.2, 2.2)
    alone = floors_of(np.array(t, float), lambda q: np.zeros(len(q)), 3.0, 0.05)[0]
    for up in (3.5, 7.0, 10.5):
        t += _slab(0, 0, 20.9, 40, up - 1.2, up + 2.2)
    floors, feet, _seen = floors_of(np.array(t, float), lambda q: np.zeros(len(q)), 3.0, 0.05)
    (ramp,), (want,) = ([h for _q, h in f if np.ndim(h)] for f in (floors, alone))
    assert np.array_equal(ramp, want) and ramp[..., 2].max() == 2.2
    assert max(z for s in floor_pads(floors, feet, [False] * len(floors), 0.5, 0.5)
               for z in s.z) <= 2.2


def _walls(x0, z0, x1, z1, foot, top):
    c = [(x0, z0), (x1, z0), (x1, z1), (x0, z1), (x0, z0)]
    return [q for (a, b), (e, f) in zip(c, c[1:]) for q in (
        ((a, foot, b), (e, foot, f), (e, top, f)), ((a, foot, b), (e, top, f), (a, top, b)))]


_POSTS = [q for x in (0, 26) for z in (0, 26) for q in _walls(x, z, x + 1, z + 1, 0.0, 4.0)]


@pytest.mark.parametrize("model, ground, stands, want", [
    # SPJC -12.031057,-77.113781: a road on side walls drawn 9 m into level ground, a hall by it
    (_slab(0, 0, 30, 60, 0, 0) + _slab(40, 0, 52, 60, 5, 5) + _walls(40, 0, 44, 60, -8.8, 5)
     + _walls(48, 0, 52, 60, -8.8, 5), 0.0, 0.0, [0.0]),
    # KBUR 34.195452,-118.353234: a roof on posts; KATL 33.645029,-84.449953: a deck 8.5 m up
    (_slab(0, 0, 27, 27, 4, 4) + _POSTS, 0.0, 0.0, []),
    (_slab(0, 0, 60, 14, 0, 0) + _walls(0, 0, 60, 14, -1, 1), -8.5, -8.5, []),
    # a terraced hall down a slope the survey goes down with, and a hall on walls as deep
    (_slab(0, 0, 30, 20, 0, 0) + _slab(0, 20, 30, 40, -4, -4) + _slab(0, 40, 30, 60, -8, -8),
     lambda z: -np.clip((z // 20) * 4, 0, 8), 0.0, [-8.0, -4.0, 0.0]),
    (_slab(0, 0, 40, 20, 6, 6) + _walls(0, 0, 40, 20, -6, 6), -6.5, 0.0, [-6.0]),
    # a floor over a yard no ground is near
    (_slab(0, 0, 30, 30, 0, 0) + _slab(30, 0, 60, 30, -14, -14) + _slab(30, 0, 60, 30, 5, 5),
     -9.0, 0.0, [0.0]),
    # KLAX 33.941249,-118.378706: a trench of walls and beams, no floor (each
    # beam a floor of its own); a hall's footing
    (_walls(0, 0, 10, 60, -7.5, 1) + [q for z in range(6, 60, 8) for q in _slab(
        0, z, 10, z + 1, 0, 0)], 0.0, 0.0, [-7.5, 0.0]),
    (_walls(0, 0, 10, 60, -7.5, 1) + _slab(0, 0, 10, 60, 1, 1), 0.0, 0.0, []),
    # GEML 35.273535,-2.952199: a wall's top, the survey blurred from 8 m under it to the field
    # behind; KATL 33.638386,-84.451839: a deck from bank to bank over a road's cut
    (_slab(0, 0, 60, 8, -16, -16), lambda z: np.interp(z, [-4, 12], [-24, -17]), 0.0, [-16.0]),
    (_slab(0, 0, 60, 8, -16, -16), lambda z: np.where(abs(z - 4) < 5, -24.0, -17.0), 0.0, [])])
def test_a_height_a_storey_off_is_ground_where_the_survey_is_there(model, ground, stands, want):
    from auto_patch_v2.airport.underside_grid import floors_of
    floors, *_feet = floors_of(np.array(model, float), lambda q: ground(np.asarray(q)[:, 1]) if (
        callable(ground)) else np.full(len(q), ground), 3.0, 0.05, 2.0, stands)
    assert sorted(h for _q, h in floors) == want


#: a forecourt at the zero, open over a road down through it (not where it runs under the
#: forecourt, 10 m) and over a light well; under it a cellar
_FORECOURT = (
    _slab(0, 0, 20, 60, 0, 0) + _slab(30, 0, 50, 60, 0, 0) + _slab(50, 0, 60, 20, 0, 0)
    + _slab(50, 30, 60, 60, 0, 0) + _slab(60, 0, 90, 60, 0, 0) + _slab(20, 25, 30, 35, 0, 0)
    + _slab(20, 0, 30, 25, 0, -5) + _slab(20, 25, 30, 35, -5, -5) + _slab(20, 35, 30, 60, -5, 0)
    + _walls(50, 20, 60, 30, -12, 0) + _slab(50, 20, 60, 30, -12, -12)
    + _walls(65, 30, 85, 55, -4, 0) + _slab(65, 30, 85, 55, -4, -4))


@pytest.mark.parametrize("ground, side", [(0.5, 1), (-1.4, 1), (0.5, -1)])
def test_a_floor_deep_under_the_survey_is_ground_where_the_sky_sees_it(ground, side):
    """LFLL 45.720696,5.076972: a road 5.5 m down through a forecourt and the light wells
    beside it, 12 m, were read as cellars, for the survey knows nothing of them, and filled
    level with the forecourt.  The road stays low where it passes under the forecourt; the
    cellar there, under its floor alone, is not dug, whichever ``side`` its faces show."""
    from auto_patch_v2.airport.underside_grid import floors_of
    floors = floors_of(np.array(_FORECOURT, float)[:, ::side], lambda q: np.full(len(q), ground),
                       3.0, 0.05, 2.0)[0]

    def at(x, z):
        (h,), p = [h for q, h in floors if q.contains(shapely.Point(x, z))], np.array([[x, z]])
        return float(on_triangles(h, p)[0]) if np.ndim(h) else h
    assert at(10, 30) == at(40, 50) == at(75, 42) == 0.0        # (the last: over the cellar)
    assert [at(25, 12), at(25, 30), at(25, 50)] == pytest.approx([-2.4, -5.0, -2.0], abs=0.01)
    assert at(55, 25) == -12.0


@pytest.mark.parametrize("down, over, bank, deck, want", [
    (-6.0, 0.0, 0.5, False, True),      # (40 %, a bank down to a railway)
    (-12.0, 0.0, 0.5, False, False),    # (80 %: stairs, a hopper)
    (-6.0, 6.0, 0.5, False, False),     # (a roof's slope, all of it over the zero)
    (-6.0, 0.0, 0.5, True, False),      # (the underside of a deck, LOWS 47.8022,13.0425)
    (-6.0, 0.0, 0.0, False, False)])
def test_a_bank_drawn_down_from_the_zero_is_a_floor_a_roof_s_slope_is_none(
        down, over, bank, deck, want):
    """LFLL 45.721434,5.075121: the slopes beside a station, 21 to 45 %, were neither floor
    nor wall, and our ground lay level over them, up to 10 m."""
    from auto_patch_v2.airport.underside_grid import floors_of
    t = _slab(0, 0, 40, 30, over, over) + _slab(0, 30, 40, 45, over, down + over) + _slab(
        0, 45, 40, 60, down, down) + _slab(0, -20, 40, 0, 0, 0) + _slab(
            0, 30, 40, 45, 1.5, down + 1.5) * deck
    floors = floors_of(np.array(t, float), lambda q: np.where(
        np.asarray(q)[:, 1] > 40, down, 0.0), 3.0, 0.05, 2.0, bank=bank)[0]
    leans = [h for _q, h in floors if np.ndim(h)]
    assert bool(leans) == want
    if want:
        assert on_triangles(leans[0], np.array([[20.0, 37.5]]))[0] == pytest.approx(down / 2)


@pytest.mark.parametrize("spread, level", [(900, None), (0, 95.0)])
def test_a_track_that_only_passes_a_hangar_says_nothing_of_its_pad(tmp_path, spread, level):
    """KPHX 33.436019,-112.015159: two piers of a track 1 km long stood by a hangar with
    no height of its own, and its pad took the track's, 4.4 m over the apron (owner
    2026-12-29).  Its own height stays what our ground is kept under it by; a model that
    stands there whole says the level, however small."""
    model(tmp_path / "hall.obj", *HALL)
    model(tmp_path / "track.obj", (0, 0, 12, 10, 6.0, "walls"), *[
        (x, 0, x + 4, 10, 6.0, "walls") for x in range(100, spread, 40)])
    dump = "OBJECT_DEF hall.obj\nOBJECT_DEF track.obj\nOBJECT 0 0 0 0\nOBJECT_AGL 1 0 0 0 0"
    far = Shape("pad", 3, 1, ((9e3, 0.0), (9e3 + 9, 0.0), (9e3 + 9, 9.0)), (95.0,) * 3)
    ground = Ground("", "", "", (far,), {}, outlines=(), placed=(Placed(
        "a", (1,), "track.obj", 0.0, 0.0, (0.0, 0.0), 95.0, 0.0, 600.0, (0.0, 0.0), 0.0,
        True, 0.0, "drawn with", 3),))
    got = undersides_of(str(tmp_path), {"a": dump}, ground, lambda a, b: (a, b), 5.0, 3.0)
    hall = max(got, key=lambda a: a.stands.area)
    assert hall.level == level
    if level is None:
        track, = (a for a in got if a is not hall)
        assert (track.level, track.structure, track.stands.area) == (95.0, 3, 0.0)


def test_the_seam_and_the_floors_look_at_each_plan_and_cell_once(monkeypatch):
    """LOWS 1.0.651: 56 minutes.  Every point asked every plan of his ground along all its
    corners, and every floor of a model scanned the whole grid.  The points at two
    plans, on a slope, past the reach and over his level read as they did one by one."""
    from auto_patch_v2.airport import underside_grid as grid

    def plan(n, x, *z):
        q = ((x, 0.0), (x + 20.0, 0.0), (x + 20.0, 20.0), (x, 20.0))
        return Shape("pad", n, n, q, z)
    his = (plan(1, 0.0, *(100.0,) * 4), plan(2, 20.5, 100.0, 104.0, 104.0, 100.0),
           plan(3, 70.0, *(99.0,) * 4))
    ground = Ground("", "", "", his, {}, outlines=tuple(s.polygon for s in his))
    x, y = (q.ravel() for q in np.meshgrid(np.arange(-3.0, 95.0, 0.5), np.arange(-3.0, 24.0)))
    up = np.where(np.arange(len(x)) % 7, 0.0, 9.0)
    pts = np.c_[x, y, up, np.zeros(len(x))]
    seen = []
    real = shapely.STRtree.query
    monkeypatch.setattr(shapely.STRtree, "query", lambda t, g, *a, **k: seen.append(
        np.size(g)) or real(t, g, *a, **k))
    at, whose = grid._seam(ground, pts, 1.0)
    order = [s.polygon for s in his]
    for k, (px, py) in enumerate(zip(x, y, strict=True)):
        p = shapely.Point(px, py)
        near = [n for n, q in enumerate(order) if q.dwithin(p, 1.0)] if not up[k] else []
        assert (whose[k] - 1 in near) if near else (np.isnan(at[k]) and whose[k] == 0)
        if near:
            s = his[whose[k] - 1]
            on = shapely.get_coordinates(shapely.shortest_line(p, s.polygon))[1:]
            assert at[k] == s.at(on)[0]
    assert max(seen) < len(pts) / 10            # (not once per point)


@pytest.mark.parametrize("wide, floors", ((1.0, 0), (12.0, 1)))
def test_a_wall_s_own_foot_is_no_floor(wide, floors):
    """KATL 33.638654,-84.417116, a pack with no ground of its own: an apron's wall 336 m
    long, its foot 6 m under its zero, was lifted 18 m.  A hall as open below stands on
    its walls where the survey is at their foot."""
    from auto_patch_v2.airport.underside_grid import floors_of
    x = np.array([(0, 0), (60, 0), (60, wide), (0, wide), (0, 0)], float)
    top, foot = (np.insert(x, 1, y, axis=1) for y in (8.0, -6.0))
    quads = [(top[0], top[1], top[2], top[3]),
             *((foot[k], foot[k + 1], top[k + 1], top[k]) for k in range(4))]
    t = np.array([q for a, b, c, d in quads for q in ((a, b, c), (a, c, d))])
    got, *_feet = floors_of(t, lambda q: np.full(len(q), -6.0), 3.0, 0.05, 2.0)
    assert len(got) == floors


def test_walls_alone_that_enclose_a_building_get_a_pad_the_legs_of_a_walkway_do_not():
    """KMSO 46.911529,-114.092302, a tower 36 m high drawn as walls with a door and no floor,
    stood 3 m in the ground at one side; KCOS 38.797302,-104.699371, a walkway on frames,
    stood with each of them in a pit."""
    from auto_patch_v2.airport.underside_grid import floors_of

    def read(roof, up, *walls):
        x0, y0, x1, y1 = roof
        quads = [((x0, up, y0), (x1, up, y0), (x1, up, y1), (x0, up, y1)), *(
            ((a, 0.0, b), (c, 0.0, d), (c, up, d), (a, up, b)) for a, b, c, d in walls)]
        t = np.array([q for a, b, c, d in quads for q in ((a, b, c), (a, c, d))], float)
        return floors_of(t, lambda q: np.zeros(len(q)), 3.0, 0.05, 2.0)[0]
    (plan, z), = read((0, 0, 14, 14), 36.0, (0, 0, 14, 0), (0, 0, 0, 14), (14, 0, 14, 14),
                      (0, 14, 3, 14), (11, 14, 14, 14))
    assert z == 0.0 and plan.area == pytest.approx(14 * 14, rel=0.2)
    assert not read((0, 0, 62, 5), 5.0, *(
        (x + a, b, x + c, d) for x in range(0, 61, 12) for a, b, c, d in (
            (0, 0, 0, 5), (1.5, 0, 1.5, 5), (0, 0, 1.5, 0), (0, 5, 1.5, 5))))


def test_a_floor_is_laid_on_from_a_drawn_floor_and_never_starts_one():
    """HECA 30.129184,31.400886 (2026-12-31): between the walls of a ramp's foot, under the
    terminal's roof and 32 m before it, a pad of the terminal's level took the road beside
    it 11 m up.  The hall, whose walls stand on the ground, is whole to them."""
    from auto_patch_v2.airport.underside_grid import floors_of
    walls = [(0, 0, 40, 0), (40, 0, 40, 40), (40, 40, 0, 40), (0, 40, 0, 0),
             (70, 10, 70, 17.5), (77, 10, 77, 17.5), (71.5, 8, 75.5, 8)]    # (each too short)
    quads = [((0, 9.0, 0), (90, 9.0, 0), (90, 9.0, 40), (0, 9.0, 40)), *(
        ((a, 0.0, b), (c, 0.0, d), (c, 9.0, d), (a, 9.0, b)) for a, b, c, d in walls)]
    t = np.array([q for a, b, c, d in quads for q in ((a, b, c), (a, c, d))], float)
    floors, *_rest = floors_of(t, lambda q: np.zeros(len(q)), 3.0, 0.05, 2.0)
    plan = shapely.union_all([q for q, _h in floors])
    assert plan.bounds[2] < 45 and plan.area == pytest.approx(1600, rel=0.1)


def test_a_model_is_read_once_while_its_ground_is_derived(tmp_path, monkeypatch):
    model(tmp_path / "hall.obj", *HALL)
    model(tmp_path / "far.obj", *HALL, lod=500)
    hall, far = str(tmp_path / "hall.obj"), str(tmp_path / "far.obj")
    read = []
    parse = UG.parse_obj8
    monkeypatch.setattr(UG, "parse_obj8", lambda p, **k: read.append(p) or parse(p, **k))
    with UG.read_once():
        a, b = UG.ground_model(hall), UG.ground_model(hall, afar=True)
        assert a is b and UG.ground_model(far) is None
        assert UG.ground_model(far, afar=True) is not None and read == [hall, far]
    assert np.array_equal(UG.ground_model(hall).vertices, a.vertices) and len(read) == 3
