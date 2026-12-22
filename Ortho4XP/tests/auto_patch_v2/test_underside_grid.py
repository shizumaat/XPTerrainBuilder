"""The map of undersides where a pack's author shaped no ground (owner RULINGS
2026-12-21c): made-up models in made-up dumps."""
from __future__ import annotations

import dataclasses

import numpy as np
import pytest
import shapely
from auto_patch_v2.airport import authored_ground as AG
from auto_patch_v2.airport.authored_ground import FREE_PAD, buildings
from auto_patch_v2.airport.underside_grid import floors_under, undersides_of, with_pads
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


# ── the cuts his models stand in (owner RULINGS 2026-12-21d, 22b, 22g) ────

PAD_W, PIT, PAD_E = (shapely.box(*b) for b in ((-60, 0, 0, 20), (0, 0, 40, 20), (40, 0, 100, 20)))


def dug(*plans):
    """His ground: ``(plan, height, class)``, one shape each."""
    return Ground("", "", "", tuple(
        Shape("pad", 3, k, tuple(q.exterior.coords[:-1]), (z,) * 4, cls=c, author_shape=k)
        for k, (q, z, c) in enumerate(plans)), {}, outlines=())


VALLEY = ((PAD_W, 100.0, "level pad"), (PIT, 92.0, "cut"), (PAD_E, 100.0, "level pad"))


def stood(tmp_path, ground, rows, **models):
    """``(ground outlined, ground kept, the line, the dump)`` as the loader
    makes them of ``rows`` ``(model, east, north, over)``."""
    for name, slabs in models.items():
        model(tmp_path / f"{name}.obj", *slabs)
    names = list(models)
    texts = {"a": "\n".join([f"OBJECT_DEF {n}.obj" for n in names] + [
        f"OBJECT_AGL {names.index(n)} {e} {no} {over} 0" for n, e, no, over in rows])}

    def to_xy(lon, lat):
        return lon, lat
    read = AG.Models(ground, str(tmp_path), texts, to_xy)
    drawn = AG.outlined(ground, read, floors_under(str(tmp_path), texts, to_xy, {}))
    rises = AG.outline_rises(drawn, read)
    assert np.isinf(rises).all()                        # (never pavement furniture)
    return drawn, *AG.at_standing_objects(drawn, 5.0, 2.0, 1.0, rises), texts


def area(g, k):
    return sum(s.polygon.area for s in g.ground() if s.key == dug(*VALLEY).ground()[k].key)


@pytest.mark.parametrize("floor, y, kept", [
    ((-2.0, -41.0, 2.0, -36.0), -6.0, True), ((0.05, -38.95, 0.95, -36.05), -6.0, False),
    ((-2.0, -41.0, 2.0, -36.0), 0.0, False)])
def test_a_cut_a_model_placed_over_the_ground_stands_in_is_kept_whole(tmp_path, floor, y, kept):
    """KSLC's tunnel portals: 20 m2 of floor 6 m under the model's zero in his
    pit keeps the pit whole and 5 m of the pads beside it; a speck of floor, or
    a floor at the zero (a deck across), keeps nothing."""
    drawn, g, line, _t = stood(tmp_path, dug(*VALLEY), [("m", 20, -30, 0.0)],
                               m=[(-10, 0, 10, 20, 0.0), (*floor, y)])
    assert len(drawn.outlines) == len(g.outlines) == int(kept)
    if kept:
        assert drawn.outlines[0].equals(PIT)
        # (the pads' 5 m are measured from their joint with it, NEAR_M wide)
        assert [round(area(g, k)) for k in range(3)] == [112, 800, 112]
        assert "at 1 standing object(s)" in line
    else:
        assert g.ground() == ()


def test_what_rides_on_his_ground_and_a_skirt_stand_in_no_cut(tmp_path):
    """Equipment on his pad and on the pit's floor has no floor under its own
    zero; a building beside the pit whose walls reach 5 m under it into the pit
    has walls there, no floor."""
    bus, hall = [(-5, -1, 5, 1, 0.5), (-5, -1, 5, 1, 3.0)], [(-10, -10, 10, 10, 13.0, "walls")]
    drawn, g, line, _t = stood(tmp_path, dug(*VALLEY), [
        ("bus", -20, 10, 0.0), ("bus", 20, 10, 0.0), ("lamp", 10, 10, 0.0),
        ("hall", 45, 10, -5.0)], bus=bus, lamp=[(0, 0, 1, 1, 4.0, "walls")], hall=hall)
    assert drawn.outlines == g.outlines == g.ground() == ()
    assert "at 0 standing object(s)" in line and ": 0 of 3200 m2" in line and "WARNING" not in line


def test_a_cut_says_no_level_to_what_stands_beside_it(tmp_path):
    """KSLC: the pad over the tunnel took the cut's floor, 8 m down.  Beside a
    cut and a level pad a hall takes the pad's height; beside a cut alone none."""
    row = [("hall", 0, 41, None)]                       # (over x 0..40, y 21..41)
    for plans, level in ((VALLEY, 100.0), (VALLEY[1:2], None)):
        _g, (a,) = areas(tmp_path, row, dug(*plans), hall=HALL)
        assert a.level == level


def test_the_tunnel_s_portals_are_kept_and_its_roof_takes_no_cut_s_height(tmp_path):
    """Two cuts, a model with a floor deep in each and a slab at its zero over
    our ground between them, no pad of his beside it: both cuts whole, and what
    is under the slab a pad of ours with no level."""
    far = shapely.box(100, 0, 140, 20)
    ground = dug((PIT, 92.0, "cut"), (far, 91.0, "cut"))
    tunnel = [(-28, -10, 28, 10, 0.0), (-65, -4, -35, 4, -7.0), (35, -4, 65, 4, -7.0)]
    _d, g, line, texts = stood(tmp_path, ground, [("t", 70, 10, 0.0)], t=tunnel)
    assert sum(s.polygon.area for s in g.ground()) == pytest.approx(1600.0)
    got = undersides_of(str(tmp_path), texts, g, lambda a, b: (a, b), 5.0)
    assert [a.level for a in got] == [None]
    done = with_pads(g, got, Dem())
    assert len(done.pads) == 1 and not stated(done) and not done.added.intersection(
        s.n for s in done.ground() if s.z)
