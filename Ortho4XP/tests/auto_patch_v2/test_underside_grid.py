"""The map of undersides where a pack's author shaped no ground (owner RULINGS
2026-12-21c): made-up models in made-up dumps."""
from __future__ import annotations

import dataclasses as _dc
import types

import numpy as np
import pytest
import shapely
from auto_patch_v2.airport import underside_grid
from auto_patch_v2.airport.authored_ground import FREE_PAD, buildings
from auto_patch_v2.airport.underside_grid import undersides_of, with_low_roads, with_pads
from auto_patch_v2.geom.authored_ground import Ground, Placed, Shape


def model(path, *slabs, lod=None):
    """An OBJ8 of level slabs ``(x0, z0, x1, z1, y)`` with walls from each down
    to ``y`` 0 where a sixth value asks for them."""
    v, idx = [], []

    def quad(a, b, c, d):
        k = len(v)
        v.extend((a, b, c, d))
        idx.extend((k, k + 1, k + 2, k, k + 2, k + 3))
    for x0, z0, x1, z1, y, *walls in slabs:
        quad((x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1))       # seen from above
        if walls:
            for (a, b), (c, d) in (((x0, z0), (x1, z0)), ((x1, z0), (x1, z1)),
                                   ((x1, z1), (x0, z1)), ((x0, z1), (x0, z0))):
                quad((a, y, b), (c, y, d), (c, 0.0, d), (a, 0.0, b))
    lines = ["I", "800", "OBJ", "", f"POINT_COUNTS {len(v)} 0 0 {len(idx)}"]
    lines += [f"VT {x} {y} {z} 0 1 0 0 0" for x, y, z in v]
    lines += [f"IDX {i}" for i in idx]
    if lod:
        lines.append(f"ATTR_LOD {lod} 9000")
    lines.append(f"TRIS 0 {len(idx)}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def areas(tmp_path, rows, ground=None, **models):
    for name, slabs in models.items():
        model(tmp_path / f"{name}.obj", *slabs)
    names = list(models)
    dump = "\n".join([f"OBJECT_DEF {n}.obj" for n in names] + [
        f"OBJECT {names.index(n)} {e} {no} 0" if over is None else
        f"OBJECT_AGL {names.index(n)} {e} {no} {over} 0" for n, e, no, over in rows])
    ground = ground or Ground("", "", "", (), {}, outlines=())
    return ground, undersides_of(str(tmp_path), {"a": dump}, ground,
                                 lambda lon, lat: (lon, lat), 5.0)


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
    flat = with_pads(g, got, Dem())
    assert [b.source for b in buildings(flat, [])] == [FREE_PAD]        # the hall's, ours
    assert flat.ground() == () and flat.moving() == ()                  # nothing pins the deck
    assert flat.limits() == ()                              # nothing of ours is near it

    class Hill:
        def z_many(self, x, y):
            return np.where((np.asarray(x) > 65.0) & (np.asarray(y) < 20.0), 107.0, 100.0)
    assert min(s.z2[0] for s in with_pads(g, got, Hill()).limits()) == pytest.approx(106.0)


def test_a_sunken_road_is_kept_clear_and_a_cellar_under_a_floor_is_not_dug(tmp_path):
    g, got = areas(tmp_path, [("cut", 0, 0, None), ("house", 0, 60, None)],
                   cut=[(0, 0, 60, 10, -3.0)], house=[(0, 0, 30, 20, 0.0), (0, 0, 30, 20, -3.0)])
    low = {round(h) for a in got for h, p in a.over if p.area > 20.0}
    assert low == {-3}
    assert sum(p.area for a in got for h, p in a.over if h < -1) == pytest.approx(600.0, rel=0.2)


def test_only_large_models_off_the_author_s_ground_are_read(tmp_path):
    """A model whose origin is on his ground, one narrower than 8 m, a stand-in
    for afar and a row at a fixed height are none of this map."""
    his = Ground("", "", "", (Shape("pad", 0, 0, ((-5, -5), (5, -5), (5, 5), (-5, 5)),
                                    (90.0,) * 4),), {}, outlines=())
    model(tmp_path / "far.obj", *HALL, lod=500)
    names = {"hall": HALL, "hut": [(0, 0, 5, 5, 3.0, "walls")]}
    assert areas(tmp_path, [("hall", 0, 0, None), ("hut", 90, 0, None)], his, **names)[1] == ()
    dump = "OBJECT_DEF far.obj\nOBJECT_DEF hall.obj\nOBJECT 0 200 0 0\nOBJECT_MSL 1 300 0 95 0"
    assert undersides_of(str(tmp_path), {"a": dump}, his, lambda a, b: (a, b), 5.0) == ()


def test_an_area_beside_the_author_s_ground_stands_at_it_and_moves_with_him(tmp_path):
    his = Ground("", "", "", (Shape("pad", 7, 0, ((41, -30), (90, -30), (90, 10), (41, 10)),
                                    (90.0,) * 4),), {}, outlines=())
    g, got = areas(tmp_path, [("hall", 0, 0, None)], his, hall=HALL)
    g = with_pads(g, got, Dem())
    (pad,) = [s for s in g.ground() if s.n in g.added]
    assert (pad.structure, pad.z[0]) == (7, 90.0)
    assert shapely.Polygon(pad.pts).contains(shapely.Point(0.0, 0.0))        # its origin


def his(*pads):
    """The author's ground: pads ``(corners, heights)`` of structure 7."""
    return Ground("", "", "", tuple(Shape("pad", 7, k, pts, z) for k, (pts, z) in enumerate(pads)),
                  {}, outlines=())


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
    assert [p["level"] for p in stated(with_pads(g, got, Dem()))] == [103.0]


def test_a_roof_in_a_row_of_its_own_gets_no_pad(tmp_path):
    """(2) One building in two rows at one origin, the roof alone in one: one
    pad at one level, the roof only a limit, no structure of its own."""
    g, got = areas(tmp_path, [("hall", 0, 0, None), ("roof", 0, 0, None)], his(APRON),
                   hall=HALL, roof=[(0, 0, 40, 20, 8.0)])
    flat = with_pads(g, got, Dem())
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
    flat = with_pads(g, got, Dem())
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
    flat = with_pads(g, got, Hill())
    assert flat.pads == () and flat.added == frozenset() and flat.moving() == (7,)
    assert {(s.structure, s.z2[0]) for s in flat.limits()} == {(-1, 106.0)}


def test_two_halls_under_one_track_have_two_levels(tmp_path):
    """(5) A track passes over two halls 200 m apart beside his ground at 90
    and 95 m: two pads at their own levels, the track joins neither."""
    ground = his(_box(41, -30, 90, 10, 90.0), _box(241, -30, 290, 10, 95.0))
    rows = [("hall", 0, 0, None), ("hall", 200, 0, None), ("track", -10, 5, 10.0)]
    g, got = areas(tmp_path, rows, ground, hall=HALL, track=[(0, 0, 260, 4, 0.0)])
    flat = with_pads(g, got, Dem())
    assert sorted(p["level"] for p in flat.pads) == [90.0, 95.0]
    assert all(p["clash"] == 0.0 and not p["own_shift"] for p in flat.pads)


def test_an_origin_off_its_plan_has_a_disc_never_in_another_pad(tmp_path):
    """(6) A hall drawn 10 m east of its origin: a disc of its pad at its
    level round the origin.  A hall whose origin lies in another's plan: no
    disc there, listed."""
    g, got = areas(tmp_path, [("east", 0, 0, None)], his(_box(51, -30, 90, 10, 90.0)),
                   east=[(10, 0, 50, 20, 8.0, "walls")])
    flat = with_pads(g, got, Dem())
    pads = [s for s in flat.shapes if s.n in flat.added]
    assert {z for s in pads for z in s.z} == {90.0}
    assert any(shapely.Polygon(s.pts).contains(shapely.Point(0.0, 0.0)) for s in pads)
    g, got = areas(tmp_path, [("hall", 0, 0, None), ("far", 20, -10, None)],
                   hall=HALL, far=[(60, 0, 100, 20, 8.0, "walls")])
    flat = with_pads(g, got, Dem())
    # (the first hall's origin is its plan's corner: a disc there too)
    assert sorted((p["outside"], p["in_other"]) for p in flat.pads) == [(0, 1), (1, 0)]
    hall = min(flat.of("pad"), key=lambda s: shapely.Polygon(s.pts).centroid.x)
    assert not shapely.Polygon(hall.pts).buffer(-0.01).contains(shapely.Point(80.0, -10.0))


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
    return _dc.replace(his(), placed=tuple(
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
    flat = with_pads(g, got, Dem())
    assert [p["clash"] for p in flat.pads] == [0.0] * 3


def test_a_pad_round_another_leaves_it_its_ground(tmp_path):
    """A hall in the court of another, 6 m under it: the outer pad has a hole
    there (a shape has one ring: it is cut in two), no pad lies over another."""
    ring = [(0, 0, 60, 10, 0.0), (0, 50, 60, 60, 0.0), (0, 10, 10, 50, 0.0), (50, 10, 60, 50, 0.0)]
    rows = [("ring", 0, 0, None), ("mid", 20, -20, None)]
    g, got = areas(tmp_path, rows, _held((106.0, 1), (100.0, 1), how="his ground"),
                   ring=ring, mid=[(0, 0, 20, 20, 0.0)])
    flat = with_pads(g, got, Dem())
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
        ground = _dc.replace(ground, placed=tuple(
            p._replace(how="his ground") if p.group == 1 else p for p in ground.placed))
        g, got = areas(tmp_path, rows, ground, hall=HALL)
        level[found] = {(a.level, a.structure): round(a.stands.area / 800.0) for a in got}
        assert [p["clash"] for p in with_pads(g, got, Dem()).pads] == [0.0] * len(got)
    assert level == {100.1: {(100.0, 1): 2, (106.0, 1): 2, (None, 0): 1},
                     104.7: {(104.7, 2): 1, (100.0, 1): 1, (106.0, 1): 2, (None, 0): 1}}


def test_a_track_that_dips_under_its_own_level_has_no_pad_over_it(tmp_path):
    """One model: a floor at its level, a track with walls under it 5 m down
    (MEASURED KPHX's people mover under the taxiway bridges), and a hall whose
    skirt goes 1 m into the ground.  The pad is under the floor and the hall
    alone; over the track our ground stays under its running surface, not under
    the bottom of the beam it is laid in."""
    track = [(0, 0, 40, 20, 0.0), (40, 5, 120, 11, -5.0), (40, 5, 120, 11, -7.5)]
    g, got = areas(tmp_path, [("track", 0, 0, None)], his(_box(-20, -30, -1, 10, 90.0)),
                   track=track)
    (a,) = got
    assert a.level == 90.0 and a.stands.area == pytest.approx(800.0, rel=0.2)
    ((down, plan),) = a.over
    assert down == pytest.approx(-5.0) and plan.area == pytest.approx(480.0, rel=0.2)
    pts = np.array([[5.0, 5.0, z, 2.0] for z in (-1.0, 4.0)] + [[9.0, 5.0, -5.0, 2.0]])
    i = pts[:, 0].astype(int)
    on = underside_grid._on_level(pts, np.zeros(3, int), i, np.full(3, 5))
    assert on.tolist() == [True, False, False]              # the skirt under a wall; the track's


def test_a_road_a_storey_under_the_pavement_keeps_its_level(tmp_path):
    """A road 5 m under the apron beside it, up to it at its west end, under a
    deck the survey shows in its place: ground of ours at its own level, a
    road's clearance under the deck, no steeper than a road, a step along the
    apron, and no pad over it.  With the apron at its level it is left alone."""
    from types import SimpleNamespace as New

    from auto_patch_v2.law import Law
    law = Law.for_airport("KPHX")
    x = [0.0, 100.0, 180.0, 300.0]

    class Cut:
        def __init__(self, apron):
            self.apron = apron

        def z_many(self, e, n):
            e, n = np.asarray(e, float), np.asarray(n, float)
            road = np.interp(e, x, [105.0, 100.0, 100.0, 100.0])
            road = np.where((e > 118.0) & (e < 126.0), 105.0, road)
            return np.where(np.abs(n) < 4.0, road, self.apron)
    apron = New(outer=((0, -60), (300, -60), (300, -4), (0, -4)), holes=())
    way = New(id=1, tags={"highway": "service"}, points=((0.0, 0.0), (300.0, 0.0)))
    deck = Shape("deck", 7, 5, ((118, -9), (126, -9), (126, 9), (118, 9)), (105.5,) * 4,
                 (104.8,) * 4)
    ground = his(_box(290, 20, 310, 40, 100.0))
    over = _dc.replace(ground, shapes=(_dc.replace(deck, derived=True),))
    got = with_low_roads(ground, [way], [apron], over, Cut(105.0), law)
    (road,) = [s for s in got.shapes if s.n in got.added]
    at = np.c_[np.linspace(20.0, 299.0, 100), np.zeros(100)]
    z = road.at(at)
    assert z[-1] == pytest.approx(100.0, abs=0.1) and z[0] > 103.0
    assert np.abs(np.diff(z) / np.diff(at[:, 0])).max() <= 0.101
    clear = road.at([[122.0, 0.0]])[0]
    assert clear == pytest.approx(100.0, abs=0.1)      # as in the open, 4.2 m clear
    side = [s.line for s in got.of("step")]
    assert any(ln.length > 200.0 and ln.bounds[1] == pytest.approx(-4.0) for ln in side)
    flat = with_pads(got, areas(tmp_path, [("hall", 200, 12, None)], hall=HALL)[1], Dem())
    pads = [s.polygon for s in flat.shapes if s.kind == "pad" and s.n > road.n]
    assert pads and all(p.intersection(road.polygon).area < 1.0 for p in pads)
    assert road.n in flat.added
    assert with_low_roads(ground, [way], [apron], ground, Cut(101.0), law) is not None
    assert not with_low_roads(ground, [way], [apron], ground, Cut(101.0), law).added
    # (his models stand on a pad under the survey: it keeps its place)
    pad = Shape("pad", 7, 6, ((150, -9), (180, -9), (180, 9), (150, 9)), (97.5,) * 4)
    low = with_low_roads(ground, [way], [apron], _dc.replace(
        ground, shapes=(pad,), added=frozenset({6})), Cut(105.0), law)
    either = [s.polygon for s in low.shapes if s.n in low.added]
    assert len(either) == 2 and all(p.intersection(pad.polygon).area < 1.0 for p in either)
    # (pads of ours along its side, at the road: the apron the survey shows
    # there is over them, and a bridge past a pad is no ground)
    pad = Shape("pad", 7, 6, ((0, -14), (300, -14), (300, -4), (0, -4)), (100.0,) * 4)
    level = _dc.replace(ground, shapes=(pad,), added=frozenset({6}))
    assert not with_low_roads(ground, [way], [apron], level, Cut(105.0), law).added
    pad = _dc.replace(pad, pts=((0, -14), (300, -14), (300, -8), (0, -8)))
    level = _dc.replace(level, shapes=(pad,))
    assert with_low_roads(ground, [way], [apron], level, Cut(105.0), law).added
    span = New(id=2, tags={"highway": "service", "bridge": "yes"},
               points=((0.0, -6.0), (300.0, -6.0)))
    assert not with_low_roads(ground, [way, span], [apron], level, Cut(105.0), law).added


@pytest.mark.parametrize(("up", "n"), [(5.0, 0), (1.0, 1)])
def test_a_road_that_runs_on_onto_his_ground_a_storey_up_is_no_low_road(up, n):
    """MEASURED KPHX: a ramp of his ends 7 m over a cut and goes on past it; the
    survey between shows the cut, and the ramp's road was laid in it."""
    from types import SimpleNamespace as New

    from auto_patch_v2.law import Law
    apron = New(outer=((0, -60), (300, -60), (300, -4), (0, -4)), holes=())
    way = New(id=1, tags={"highway": "service"}, points=((0.0, 0.0), (300.0, 0.0)))

    class Cut:
        def z_many(self, e, n):
            return np.where(np.abs(np.asarray(n, float)) < 4.0, 100.0, 105.0)
    ground = his(_box(200, -5, 300, 5, 100.0 + up))
    got = with_low_roads(ground, [way], [apron], ground, Cut(), Law.for_airport("KPHX"))
    assert len(got.added) == n


def test_under_a_bridge_or_a_deck_low_roads_are_one_network_read_from_the_open():
    """MEASURED KDFW, the lower roads at Terminal D: 175 and 171 in the open,
    182 under the upper road and the roof next to it; two of them meet there.
    With no cover, or a climb a road may make beside one, the survey stands."""
    from auto_patch_v2.law import Law
    law = Law.for_airport("KPHX")

    class Roof:
        def __init__(self, top):
            self.top = top

        def z_many(self, x, y):
            x, y = np.asarray(x, float), np.asarray(y, float)
            line = 175.0 - 0.02 * x
            return np.where((x >= 60.0) & (x <= 112.0), self.top, line) if self.top else (
                171.0 + 0.08 * x)

    def way(*pts):
        return types.SimpleNamespace(tags={"highway": "service"}), shapely.LineString(pts)
    roads = [way((0, 0), (90, 0)), way((90, 0), (200, 0)), way((90, 0), (90, 40))]
    bridge = [shapely.box(64, -60, 96, 60)]
    read = underside_grid._low_network
    (s1, a), (s2, b), (_s3, c) = read(roads, [], bridge, Roof(182.0), law)
    assert a[-1] == pytest.approx(b[0]) == pytest.approx(c[0])          # one height where they meet
    assert np.abs(np.r_[a - (175.0 - 0.02 * s1), b - (173.2 - 0.02 * s2)]).max() < 0.1
    assert c == pytest.approx(np.full(len(c), c[0]))
    deck = Shape("deck", 0, 1, ((64, -60), (96, -60), (96, 60), (64, 60)), (181.5,) * 4,
                 (181.0,) * 4)
    (_s, d), *_ = read(roads[:2], [deck], [], Roof(182.0), law)
    assert d == pytest.approx(a, abs=0.1)
    (_s, bare), *_ = read(roads[:2], [], [], Roof(182.0), law)
    assert bare.max() > 176.0
    (s, climb), *_ = read(roads[:2], [], bridge, Roof(None), law)
    assert climb == pytest.approx(171.0 + 0.08 * s, abs=0.05)
